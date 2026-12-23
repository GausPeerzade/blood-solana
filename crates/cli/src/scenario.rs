//! Declarative on-chain tests: one TOML file of cases, each an instruction with its accounts and
//! what must be true afterwards. The same file runs against any implementation of a program, which
//! is what makes the benchmarks compare like with like.

use litesvm::{types::TransactionMetadata, LiteSVM};
use serde::Deserialize;
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;
use std::collections::{BTreeMap, BTreeSet};

pub const PROGRAM: [u8; 32] = [7; 32];
const FEE_PAYER: &str = "fee payer";
const RESERVED: &[&str] = &["program", "system", "token"];
const TOKEN: &str = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Suite {
    #[serde(rename = "case")]
    pub cases: Vec<Case>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Case {
    pub name: String,
    /// Instruction data, as fields: `u8:1`, `u64:500`, `0xc0ffee`, `key:NAME`, `bump:NAME`.
    #[serde(default)]
    data: Vec<String>,
    #[serde(default)]
    accounts: Vec<AccountSpec>,
    /// `ok`, or the runtime's name for the error, such as `InvalidAccountOwner` or `Custom(1)`.
    #[serde(default = "ok")]
    expect: String,
    #[serde(default)]
    after: BTreeMap<String, After>,
    /// Text one of the log lines must contain.
    log: Option<String>,
    return_data: Option<Vec<String>>,
    /// The clock's unix time.
    now: Option<i64>,
    /// Whether benchmarks report this case. Failure cases usually are not interesting there.
    #[serde(default)]
    pub bench: bool,
}

fn ok() -> String {
    "ok".into()
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct AccountSpec {
    name: String,
    /// Repeats an account already listed, by name.
    #[serde(default)]
    again: bool,
    #[serde(default)]
    signer: bool,
    #[serde(default)]
    writable: bool,
    lamports: Option<u64>,
    /// `system`, `program`, `token`, or the name of an account.
    owner: Option<String>,
    /// Fields, as in `Case::data`. `zero:N` is N zero bytes.
    #[serde(default)]
    data: Vec<String>,
    /// Seeds of a program-derived address: `str:vault`, or any field.
    pda: Option<Vec<String>>,
    /// Take the first bump the runtime refuses instead, because its address is on the curve: no program
    /// can sign for it. `bump:NAME` is that bump.
    #[serde(default)]
    on_curve: bool,
    /// Do not create it: the account does not exist before the instruction.
    #[serde(default)]
    missing: bool,
    /// Listed for `key:` and `owner` only; the instruction does not receive it.
    #[serde(default)]
    hidden: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct After {
    /// An account whose lamports ran out no longer exists.
    exists: Option<bool>,
    data: Option<Vec<String>>,
    lamports: Option<u64>,
    /// The balance of an SPL token account.
    tokens: Option<u64>,
    owner: Option<String>,
}

pub struct Outcome {
    pub units: u64,
    /// `ok`, or the error's name.
    pub result: String,
}

/// Names to addresses for one case. Plain names hash to a fixed keypair, so runs are identical.
struct World {
    addresses: BTreeMap<String, Address>,
    bumps: BTreeMap<String, u8>,
}

fn on_curve(seeds: &[&[u8]], program: &Address) -> Result<(Address, u8), String> {
    let refused = |bump: &u8| Address::create_program_address(&[seeds, &[&[*bump]]].concat(), program).is_err();
    let bump = (0..=255).rev().find(refused).ok_or("every bump gives an address off the curve")?;
    let last = [bump];
    let parts = [seeds, &[&last, program.as_ref(), b"ProgramDerivedAddress"]].concat();
    Ok((Address::new_from_array(solana_sha256_hasher::hashv(&parts).to_bytes()), bump))
}

fn keypair(name: &str) -> Keypair {
    let mut seed = [0u8; 32];
    for (i, b) in name.bytes().enumerate() {
        seed[i % 32] = seed[i % 32].wrapping_mul(31).wrapping_add(b);
    }
    Keypair::new_from_array(seed)
}

impl World {
    fn address(&self, name: &str) -> Result<Address, String> {
        match name {
            "program" => return Ok(Address::new_from_array(PROGRAM)),
            "system" => return Ok(Address::default()),
            "token" => return Ok(TOKEN.parse().unwrap()),
            _ => {}
        }
        if let Some(a) = self.addresses.get(name) {
            return Ok(*a);
        }
        Err(format!("no account named `{name}`"))
    }

    fn bytes(&self, fields: &[String]) -> Result<Vec<u8>, String> {
        let mut out = Vec::new();
        for field in fields {
            out.extend(self.field(field)?);
        }
        Ok(out)
    }

    fn field(&self, field: &str) -> Result<Vec<u8>, String> {
        let wrong = || format!("cannot read field `{field}`");
        if let Some(hex) = field.strip_prefix("0x") {
            if hex.len() % 2 != 0 || !hex.is_ascii() {
                return Err(wrong());
            }
            return (0..hex.len() / 2).map(|i| u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).map_err(|_| wrong())).collect();
        }
        let (kind, value) = field.split_once(':').ok_or_else(wrong)?;
        let number = |max: u64| value.replace('_', "").parse::<u64>().ok().filter(|v| *v <= max).ok_or_else(wrong);
        Ok(match kind {
            "u8" => vec![number(255)? as u8],
            "u16" => (number(u64::from(u16::MAX))? as u16).to_le_bytes().to_vec(),
            "u32" => (number(u64::from(u32::MAX))? as u32).to_le_bytes().to_vec(),
            "u64" => number(u64::MAX)?.to_le_bytes().to_vec(),
            "i64" => value.parse::<i64>().map_err(|_| wrong())?.to_le_bytes().to_vec(),
            "zero" => vec![0; number(10 << 20)? as usize],
            "str" => value.as_bytes().to_vec(),
            "key" => self.address(value)?.to_bytes().to_vec(),
            "bump" => vec![*self.bumps.get(value).ok_or_else(wrong)?],
            // An initialized SPL mint and token account, so cases need not spell their layouts.
            "mint" => mint(number(255)? as u8),
            "tokens" => {
                let parts: Vec<&str> = value.split(',').collect();
                let [mint, owner, amount] = parts[..] else { return Err(wrong()) };
                token_account(self.address(mint)?, self.address(owner)?, amount.parse().map_err(|_| wrong())?)
            }
            _ => return Err(wrong()),
        })
    }
}

fn mint(decimals: u8) -> Vec<u8> {
    let mut d = vec![0; 82];
    d[36..44].copy_from_slice(&u64::MAX.to_le_bytes());
    d[44] = decimals;
    d[45] = 1;
    d
}

fn token_account(mint: Address, owner: Address, amount: u64) -> Vec<u8> {
    let mut d = vec![0; 165];
    d[..32].copy_from_slice(mint.as_ref());
    d[32..64].copy_from_slice(owner.as_ref());
    d[64..72].copy_from_slice(&amount.to_le_bytes());
    d[108] = 1;
    d
}

impl Case {
    /// Runs the case on a fresh VM. `Err` says which expectation failed.
    pub fn run(&self, program: &[u8]) -> Result<Outcome, String> {
        self.run_on(program, LiteSVM::new())
    }

    /// Runs the case on `svm`, which must be new.
    pub fn run_on(&self, program: &[u8], svm: LiteSVM) -> Result<Outcome, String> {
        let (outcome, wrong) = self.attempt(program, svm)?;
        match wrong {
            None => Ok(outcome),
            Some(why) => Err(why),
        }
    }

    /// Runs the case and also says which expectation failed, if one did. `Err` means that the case
    /// itself could not be run.
    pub fn attempt(&self, program: &[u8], mut svm: LiteSVM) -> Result<(Outcome, Option<String>), String> {
        let program_id = Address::new_from_array(PROGRAM);
        let mut world = World { addresses: BTreeMap::new(), bumps: BTreeMap::new() };
        for a in self.accounts.iter().filter(|a| !a.again) {
            let address = match &a.pda {
                None => match a.name.as_str() {
                    name if RESERVED.contains(&name) => continue,
                    name => keypair(name).pubkey(),
                },
                Some(seeds) => {
                    let seeds = seeds.iter().map(|s| world.field(s)).collect::<Result<Vec<_>, _>>()?;
                    let seeds: Vec<&[u8]> = seeds.iter().map(Vec::as_slice).collect();
                    let (address, bump) = if a.on_curve { on_curve(&seeds, &program_id)? } else { Address::find_program_address(&seeds, &program_id) };
                    world.bumps.insert(a.name.clone(), bump);
                    address
                }
            };
            if world.addresses.insert(a.name.clone(), address).is_some() {
                return Err(format!("account `{}` is listed twice; write `again = true`", a.name));
            }
        }

        svm.add_program(program_id, program).map_err(|e| format!("the VM refused the program: {e:?}"))?;
        if let Some(now) = self.now {
            let mut clock = svm.get_sysvar::<solana_clock::Clock>();
            clock.unix_timestamp = now;
            svm.set_sysvar(&clock);
        }
        let payer = keypair(FEE_PAYER);
        svm.airdrop(&payer.pubkey(), 1_000_000_000).map_err(|e| format!("{e:?}"))?;
        let mut metas = Vec::new();
        let mut signers = vec![payer.insecure_clone()];
        for a in &self.accounts {
            let address = world.address(&a.name)?;
            if a.signer && !signers.iter().any(|k| k.pubkey() == address) {
                signers.push(keypair(&a.name));
            }
            if !a.hidden {
                metas.push(AccountMeta { pubkey: address, is_signer: a.signer, is_writable: a.writable });
            }
            if a.missing || a.again || RESERVED.contains(&a.name.as_str()) {
                continue;
            }
            let data = world.bytes(&a.data)?;
            let lamports = a.lamports.unwrap_or_else(|| svm.minimum_balance_for_rent_exemption(data.len()));
            let owner = world.address(a.owner.as_deref().unwrap_or("system"))?;
            svm.set_account(address, Account { lamports, data, owner, executable: false, rent_epoch: 0 }).map_err(|e| format!("account `{}`: {e:?}", a.name))?;
        }

        let instruction = Instruction { program_id, accounts: metas, data: world.bytes(&self.data)? };
        let message = Message::new(&[instruction], Some(&payer.pubkey()));
        let transaction = Transaction::new(&signers.iter().collect::<Vec<_>>(), message, svm.latest_blockhash());
        let (result, meta) = match svm.send_transaction(transaction) {
            Ok(meta) => ("ok".to_string(), meta),
            Err(e) => {
                let text = format!("{:?}", e.err);
                let inner = text.strip_prefix("InstructionError(0, ").and_then(|t| t.strip_suffix(')'));
                (inner.unwrap_or(&text).to_string(), e.meta)
            }
        };
        let outcome = Outcome { units: meta.compute_units_consumed, result: result.clone() };
        let wrong = self.check(&world, &svm, &result, &meta)?;
        Ok((outcome, wrong.map(|why| format!("{why}\n    {}", meta.logs.join("\n    ")))))
    }

    /// The first expectation that does not hold.
    fn check(&self, world: &World, svm: &LiteSVM, result: &str, meta: &TransactionMetadata) -> Result<Option<String>, String> {
        let fail = |why: String| Ok(Some(why));
        if result != self.expect {
            return fail(format!("expected {}, got {result}", self.expect));
        }
        if let Some(text) = &self.log {
            if !meta.logs.iter().any(|l| l.contains(text)) {
                return fail(format!("no log line contains `{text}`"));
            }
        }
        if let Some(want) = &self.return_data {
            let want = world.bytes(want)?;
            if meta.return_data.data != want {
                return fail(format!("expected return data {want:02x?}, got {:02x?}", meta.return_data.data));
            }
        }
        for (name, after) in &self.after {
            let got = svm.get_account(&world.address(name)?);
            if after.exists.is_some_and(|want| want != got.is_some()) {
                return fail(format!("`{name}` {}", if got.is_some() { "still exists" } else { "does not exist" }));
            }
            let Some(got) = got else {
                // `exists = false` says all there is to say. Anything else would hold by accident.
                if after.exists == Some(false) && after.data.is_none() && after.lamports.is_none() && after.tokens.is_none() && after.owner.is_none() {
                    continue;
                }
                return fail(format!("`{name}` does not exist; if it should not, write only `exists = false`"));
            };
            if let Some(want) = &after.data {
                let want = world.bytes(want)?;
                if got.data != want {
                    return fail(format!("`{name}` holds {:02x?}, expected {want:02x?}", got.data));
                }
            }
            if after.lamports.is_some_and(|want| want != got.lamports) {
                return fail(format!("`{name}` has {} lamports, expected {}", got.lamports, after.lamports.unwrap()));
            }
            if let Some(want) = after.tokens {
                let amount = got.data.get(64..72).map(|b| u64::from_le_bytes(b.try_into().unwrap()));
                if amount != Some(want) {
                    return fail(format!("`{name}` holds {amount:?} tokens, expected {want}"));
                }
            }
            if let Some(want) = &after.owner {
                if world.address(want)? != got.owner {
                    return fail(format!("`{name}` is owned by {}", got.owner));
                }
            }
        }
        Ok(None)
    }
}

pub fn load(path: &std::path::Path) -> Result<Suite, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    parse(&text).map_err(|e| format!("{}: {e}", path.display()))
}

fn parse(text: &str) -> Result<Suite, String> {
    let suite: Suite = toml::from_str(text).map_err(|e| e.to_string())?;
    if suite.cases.is_empty() {
        return Err("no cases".into());
    }
    let mut names = BTreeSet::new();
    for case in &suite.cases {
        if !names.insert(&case.name) {
            return Err(format!("two cases are named `{}`", case.name));
        }
        case.validate().map_err(|e| format!("case `{}`: {e}", case.name))?;
    }
    Ok(suite)
}

impl Case {
    /// Refuses a case that says something the run would quietly ignore.
    fn validate(&self) -> Result<(), String> {
        for a in &self.accounts {
            let contents = a.lamports.is_some() || a.owner.is_some() || !a.data.is_empty();
            let first = self.accounts.iter().take_while(|b| !std::ptr::eq(*b, a)).find(|b| b.name == a.name && !b.again);
            let is_pda = a.pda.is_some() || first.is_some_and(|f| f.pda.is_some());
            let why = if a.name == FEE_PAYER {
                "is the name of the account that pays the transaction's fee"
            } else if RESERVED.contains(&a.name.as_str()) && a.signer {
                "is a name for an existing program, which cannot sign"
            } else if a.hidden && a.signer {
                "is `hidden`, so the instruction would not see it sign"
            } else if RESERVED.contains(&a.name.as_str()) && (contents || a.pda.is_some() || a.missing) {
                "is a name for an existing program, so nothing about it can be set"
            } else if a.again && (contents || a.pda.is_some() || a.missing || a.hidden) {
                "is `again`, so only `signer` and `writable` can differ"
            } else if a.missing && contents {
                "is `missing`, so it has no lamports, owner or data"
            } else if is_pda && a.signer {
                "is a program-derived address, which cannot sign a transaction"
            } else if a.lamports == Some(0) {
                "has no lamports, so it would not exist; write `missing = true`"
            } else if a.again && first.is_none() {
                "is `again` but not listed before"
            } else {
                continue;
            };
            return Err(format!("account `{}` {why}", a.name));
        }
        for name in self.after.keys() {
            if !self.accounts.iter().any(|a| a.name == *name) {
                return Err(format!("`after.{name}` is not one of its accounts"));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::parse;

    #[test]
    fn refuses_cases_that_would_not_mean_what_they_say() {
        let one = |account: &str| parse(&format!("[[case]]\nname = 'x'\naccounts = [{{ name = 'a' }}, {account}]")).map(|_| ());
        assert_eq!(one("{ name = 'b', data = ['u8:1'] }"), Ok(()));
        for (account, why) in [
            ("{ name = 'token', data = ['u8:1'] }", "existing program"),
            ("{ name = 'a', again = true, lamports = 5 }", "is `again`"),
            ("{ name = 'b', again = true }", "not listed before"),
            ("{ name = 'b', hidden = true, signer = true }", "would not see it sign"),
            ("{ name = 'token', signer = true }", "cannot sign"),
            ("{ name = 'fee payer' }", "pays the transaction's fee"),
            ("{ name = 'b', pda = ['str:b'] }, { name = 'b', again = true, signer = true }", "cannot sign"),
            ("{ name = 'b', missing = true, owner = 'program' }", "is `missing`"),
            ("{ name = 'b', pda = ['str:b'], signer = true }", "cannot sign"),
            ("{ name = 'b', lamports = 0, data = ['u8:1'] }", "no lamports"),
        ] {
            assert!(one(account).unwrap_err().contains(why), "{account}");
        }
        assert!(parse("case = []").is_err());
        assert!(parse("[[case]]\nname = 'x'\n[[case]]\nname = 'x'").is_err());
        assert!(parse("[[case]]\nname = 'x'\nafter.b = { lamports = 1 }").is_err());
    }
}
