//! Runs several programs that should be the same one through random instructions, and says where they differ.
//!
//! Every instruction starts from a real case, so that many of them get past the first checks, and then changes up to
//! three things about it. What one program does is the only expectation the others have.

use crate::run::{Case, Done, Loaded};
use solana_address::Address;

/// What the programs did differently.
pub struct Difference {
    pub case: usize,
    /// The changes to that case that are needed to see it.
    pub changes: Vec<String>,
    /// What each program did.
    pub results: Vec<String>,
}

pub struct Report {
    /// Instructions that every program carried out.
    pub succeeded: u64,
    /// Instructions that every program refused.
    pub refused: u64,
    /// Transactions that the runtime refused before any program ran, so they say nothing.
    pub not_run: u64,
    /// The first few, by the number of the instruction.
    pub differences: Vec<Difference>,
}

/// More than this say nothing new.
const MOST_DIFFERENCES: usize = 5;

/// SplitMix64: the same seed gives the same instructions on every machine.
struct Random(u64);

impl Random {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    /// Less than `n`.
    fn below(&mut self, n: usize) -> usize {
        (self.next() % n as u64) as usize
    }
    /// The numbers where programs go wrong, near `old` or anywhere, of every size.
    fn number(&mut self, old: u64) -> u64 {
        match self.below(8) {
            0 => self.below(3) as u64,
            1 => u64::MAX - self.below(3) as u64,
            2 => old.wrapping_add(1),
            3 => old.wrapping_sub(1),
            4 => (1 << self.below(64)) as u64,
            5 => old / 2,
            _ => self.next() >> self.below(64),
        }
    }
}

/// Changes a word, or a byte, or the length.
fn change_bytes(bytes: &mut Vec<u8>, r: &mut Random) -> String {
    match r.below(6) {
        0 if !bytes.is_empty() => {
            let n = r.below(bytes.len());
            bytes.truncate(n);
            format!("cut to {n} bytes")
        }
        1 => {
            let n = 1 + r.below(16);
            bytes.resize(bytes.len() + n, 0);
            format!("{n} bytes longer")
        }
        2 if !bytes.is_empty() => {
            let (at, value) = (r.below(bytes.len()), r.next() as u8);
            bytes[at] = value;
            format!("byte {at} = {value}")
        }
        _ if bytes.len() >= 8 => {
            // Most fields of these programs start at a multiple of 8, some after a byte or two.
            let last = bytes.len() - 8;
            let at = if r.below(4) == 0 { r.below(last + 1) } else { r.below(last / 8 + 1) * 8 };
            let old = u64::from_le_bytes(bytes[at..at + 8].try_into().unwrap());
            let value = r.number(old);
            bytes[at..at + 8].copy_from_slice(&value.to_le_bytes());
            format!("u64 at {at} = {value}")
        }
        _ => "unchanged".into(),
    }
}

/// One change to `c`, in words.
fn change(c: &mut Case, r: &mut Random) -> String {
    let (metas, accounts) = (c.metas.len(), c.accounts.len());
    match r.below(14) {
        0 if metas > 0 => {
            let i = r.below(metas);
            c.metas[i].is_writable ^= true;
            format!("account {i} writable = {}", c.metas[i].is_writable)
        }
        1 if metas > 0 => {
            // Only taken away: there is no key for most addresses.
            let i = r.below(metas);
            c.metas[i].is_signer = false;
            format!("account {i} does not sign")
        }
        2 if metas > 1 => {
            let (i, j) = (r.below(metas), r.below(metas));
            c.metas.swap(i, j);
            format!("accounts {i} and {j} swapped")
        }
        3 | 4 if metas > 1 => {
            let (i, j) = (r.below(metas), r.below(metas));
            c.metas[i] = c.metas[j].clone();
            format!("account {i} is account {j} again")
        }
        5 if metas > 0 => {
            let n = r.below(metas);
            c.metas.truncate(n);
            format!("only {n} accounts")
        }
        6 if metas > 0 => {
            let i = r.below(metas);
            c.metas.push(c.metas[i].clone());
            format!("account {i} once more at the end")
        }
        7 if accounts > 0 => {
            let i = r.below(accounts);
            let (name, owner) = match r.below(4) {
                0 => ("the system program", Address::default()),
                1 => ("this program", c.program),
                _ => { let j = r.below(accounts); ("another account's owner", c.accounts[j].1.owner) }
            };
            c.accounts[i].1.owner = owner;
            format!("{} owned by {name}", c.accounts[i].0)
        }
        8 if accounts > 0 => {
            let i = r.below(accounts);
            // Enough to stay exempt from rent, or the transaction is refused before anything is learned.
            let lamports = 1_000_000_000 + (r.next() >> (r.below(40) + 8));
            c.accounts[i].1.lamports = Some(lamports);
            format!("{} has {lamports} lamports", c.accounts[i].0)
        }
        9 if c.now.is_some() => {
            let now = r.number(c.now.unwrap() as u64) as i64;
            c.now = Some(now);
            format!("time = {now}")
        }
        10 | 11 if accounts > 0 => {
            let i = r.below(accounts);
            let what = change_bytes(c.accounts[i].1.data.to_mut(), r);
            format!("{} data: {what}", c.accounts[i].0)
        }
        _ => format!("instruction data: {}", change_bytes(&mut c.data, r)),
    }
}

/// `TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`.
const TOKEN_PROGRAM: Address = Address::new_from_array([
    6, 221, 246, 225, 215, 101, 161, 147, 217, 203, 225, 70, 206, 235, 121, 172, 28, 180, 133, 237, 95, 91, 55, 145, 58, 140, 245, 133, 126, 255, 0, 169,
]);

/// Only the token program writes its accounts, so on a network their tags are always valid. Programs may read them or
/// not, and one that does not has nothing to answer for.
fn repair_token_account(data: &mut [u8]) {
    let (options, state, states): (&[usize], usize, u8) = match data.len() {
        165 => (&[72, 109, 129], 108, 3),
        82 => (&[0, 46], 45, 2),
        _ => return,
    };
    data[state] %= states;
    for at in options {
        let some = data[*at] & 1;
        data[*at..*at + 4].copy_from_slice(&[some, 0, 0, 0]);
    }
}

/// The case with these changes, where each has the seed it is made from.
fn changed<'a>(case: &Case<'a>, seeds: &[u64]) -> (Case<'a>, Vec<String>) {
    let mut c = case.clone();
    let words = seeds.iter().map(|s| change(&mut c, &mut Random(*s))).collect();
    for (_, a) in &mut c.accounts {
        if a.owner == TOKEN_PROGRAM {
            repair_token_account(a.data.to_mut());
        }
    }
    // Everything that could be written is compared.
    c.wanted = c.accounts.iter().map(|(a, _)| *a).collect();
    c.drop_idle_signers();
    (c, words)
}

/// What can be seen of an instruction from outside.
#[derive(PartialEq)]
enum Seen {
    /// The transaction was refused before the program ran.
    NotRun(String),
    /// The error's name. It is all there is, because the runtime undoes a failed instruction.
    Refused(String),
    /// The return data, then every account.
    Done(Vec<String>),
}

fn see(case: &Case, program: &Loaded) -> Seen {
    match program.run(case) {
        Err((_, why)) => Seen::NotRun(why),
        Ok(done) if done.logs_nothing() => Seen::NotRun(done.result),
        Ok(Done { result, .. }) if result != "ok" => Seen::Refused(result),
        Ok(done) => {
            let mut parts = vec![format!("returns {:?}", done.return_data)];
            for (address, account) in case.wanted.iter().zip(&done.accounts) {
                parts.push(match account {
                    None => format!("{address} is gone"),
                    Some(a) => format!("{address}: {} lamports, owner {}, {:?}", a.lamports, a.owner, a.data),
                });
            }
            Seen::Done(parts)
        }
    }
}

/// What each program did, if they differ: only the parts in which they do.
fn differ(case: &Case, programs: &[Loaded]) -> Option<Vec<String>> {
    let all: Vec<Seen> = programs.iter().map(|p| see(case, p)).collect();
    if all.iter().all(|s| *s == all[0]) {
        return None;
    }
    let done: Vec<&Vec<String>> = all.iter().filter_map(|s| if let Seen::Done(parts) = s { Some(parts) } else { None }).collect();
    let words = |s: &Seen| match s {
        Seen::NotRun(why) => format!("not run: {why}"),
        Seen::Refused(why) => why.clone(),
        Seen::Done(parts) => {
            let own = parts.iter().enumerate().filter(|(i, p)| done.iter().any(|d| d[*i] != **p)).map(|(_, p)| p.as_str());
            std::iter::once("ok").chain(own).collect::<Vec<_>>().join("; ")
        }
    };
    Some(all.iter().map(words).collect())
}

/// `runs` random instructions, made from `seed` and `cases`.
pub fn programs(programs: &[Vec<u8>], cases: &[Case], seed: u64, runs: u64) -> Report {
    enum One {
        Same(Seen),
        Differs(Difference),
    }
    let programs: Vec<Loaded> = programs.iter().map(|p| Loaded::new(p, cases, false)).collect();
    let one = |n: u64| {
        let mut r = Random(seed ^ n.wrapping_mul(0xd134_2543_de82_ef95));
        let case = r.below(cases.len());
        let mut seeds: Vec<u64> = (0..r.below(4)).map(|_| r.next()).collect();
        let (changed_case, _) = changed(&cases[case], &seeds);
        let first = see(&changed_case, &programs[0]);
        if programs[1..].iter().all(|p| see(&changed_case, p) == first) {
            return One::Same(first);
        }
        // Leave out every change that is not needed to see it.
        let mut i = 0;
        while i < seeds.len() {
            let mut fewer = seeds.clone();
            fewer.remove(i);
            if differ(&changed(&cases[case], &fewer).0, &programs).is_some() { seeds = fewer } else { i += 1 }
        }
        let (least, changes) = changed(&cases[case], &seeds);
        One::Differs(Difference { case, changes, results: differ(&least, &programs).unwrap_or_default() })
    };
    let results = crate::run::side_by_side(runs as usize, |n| one(n as u64));
    let mut report = Report { succeeded: 0, refused: 0, not_run: 0, differences: Vec::new() };
    for r in results {
        match r {
            One::Same(Seen::Done(_)) => report.succeeded += 1,
            One::Same(Seen::Refused(_)) => report.refused += 1,
            One::Same(Seen::NotRun(_)) => report.not_run += 1,
            One::Differs(d) if report.differences.len() < MOST_DIFFERENCES => report.differences.push(d),
            One::Differs(_) => {}
        }
    }
    report
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::wire::{Reader, Writer};

    /// A case with two accounts and 16 bytes of data.
    fn case() -> Case<'static> {
        let mut w = Writer::default();
        w.count(1);
        w.0.extend([7; 32]);
        w.u8(1);
        w.u64(1000);
        w.count(2);
        for i in [1, 2] {
            w.0.extend([i; 32]);
            w.u8(0);
            w.0.extend(TOKEN_PROGRAM.as_ref());
            w.bytes(&[1; 165]);
        }
        w.count(1);
        w.0.extend([9; 32]);
        w.count(2);
        for i in [1, 2] {
            w.0.extend([i; 32]);
            w.u8(0);
            w.u8(1);
        }
        w.bytes(&[5; 16]);
        w.count(0);
        Case::list(&mut Reader::new(w.0.leak())).unwrap().remove(0)
    }

    #[test]
    fn a_seed_always_makes_the_same_changes_and_they_reach_everything() {
        let mut words = std::collections::BTreeSet::new();
        for seed in 0..3000 {
            let (_, first) = changed(&case(), &[seed]);
            assert_eq!(first, changed(&case(), &[seed]).1);
            words.extend(first);
        }
        for what in ["writable", "swapped", "again", "only 0 accounts", "once more", "owned by this program", "lamports", "time = ", "data: cut", "instruction data: u64 at 8 = 18446744073709551615"] {
            assert!(words.iter().any(|w| w.contains(what)), "no change with {what}");
        }
    }

    #[test]
    fn token_accounts_stay_ones_the_token_program_writes() {
        for seed in 0..3000 {
            for (_, a) in changed(&case(), &[seed, seed + 1]).0.accounts {
                if a.owner == TOKEN_PROGRAM && a.data.len() == 165 {
                    assert!(a.data[108] < 3);
                    for at in [72, 109, 129] {
                        assert!(a.data[at] < 2 && a.data[at + 1..at + 4] == [0; 3]);
                    }
                }
            }
        }
    }
}
