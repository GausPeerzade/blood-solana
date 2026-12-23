//! Writes `tools/cli/address_vectors_tests.blood`: what Solana's own code answers where the tool derives
//! addresses itself. Run it from the repository when either side changes:
//! `cargo run -p blood-solana-vm --example vectors > tools/cli/address_vectors_tests.blood`

use solana_address::Address;
use solana_keypair::Keypair;
use solana_signer::Signer;

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn main() {
    println!("/// Written by `crates/vm/examples/vectors.rs` with Solana's own code. Do not edit.\nnamespace blood_solana\n");
    println!("test \"keys and addresses are Solana's\" {{");
    let names = ["a", "fee payer", "vault", "a name that is longer than thirty-two bytes, so it wraps", "é"];
    let keys: Vec<Address> = names.iter().map(|name| {
        let mut seed = [0u8; 32];
        for (i, b) in name.bytes().enumerate() {
            seed[i % 32] = seed[i % 32].wrapping_mul(31).wrapping_add(b);
        }
        let key = Keypair::new_from_array(seed).pubkey();
        println!("    assert base58(std.crypto.ed25519_public(secret_of(\"{name}\"))) == \"{key}\"");
        key
    }).collect();
    println!("    assert base58(SYSTEM_PROGRAM) == \"{}\"", Address::default());
    println!("    assert base58(TOKEN_PROGRAM) == \"TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA\"\n}}\n");

    println!("priv const DERIVED: [(str, str, u8); 40] = [");
    let program = Address::new_from_array([7; 32]);
    for n in 0..40u8 {
        let seeds: [&[u8]; 3] = [b"vault", keys[usize::from(n) % keys.len()].as_ref(), &[n]];
        let (address, bump) = Address::find_program_address(&seeds, &program);
        println!("    (\"{}\", \"{address}\", {bump}),", hex(&seeds.concat()[5..]));
    }
    println!("]\n\ntest \"derived addresses are Solana's\" {{\n    for (seeds, address, bump) in DERIVED {{\n        let bytes = std.bytes.Bytes.new()\n        let _ = bytes.push_hex_decoded(seeds)?\n        let parts: Vec<Vec<u8>> = [b\"vault\", bytes.view_of()[0..32].to_vec(), bytes.view_of()[32..].to_vec()]\n        let got = derived(parts, [7; 32], false)?\n        assert base58(got.0) == address\n        assert got.1 == bump\n    }}\n}}\n");

    // The points where a field's arithmetic goes wrong first, then many that look random.
    let mut points: Vec<[u8; 32]> = Vec::new();
    for low in 0..=255u8 {
        for rest in [0u8, 0xff] {
            if low < 24 || low > 0xe0 {
                let mut p = [rest; 32];
                p[0] = low;
                points.push(p);
                p[31] ^= 0x80;
                points.push(p);
            }
        }
    }
    let mut last = keys[0].to_bytes();
    for _ in 0..400 {
        last = Keypair::new_from_array(last).pubkey().to_bytes();
        last[0] ^= 1; // half of these are no longer on the curve
        points.push(last);
    }
    println!("test \"the curve is Solana's\" {{\n    for (point, on) in POINTS {{\n        let hex = std.bytes.Bytes.new()\n        let _ = hex.push_hex_decoded(point)?\n        let bytes: [u8; 32] = [0; 32]\n        for i in 0..32 {{ bytes[i] = hex.byte(i) }}\n        assert is_on_curve(bytes) == on\n    }}\n}}\n");
    println!("priv const POINTS: [(str, bool); {}] = [", points.len());
    for p in points {
        println!("    (\"{}\", {}),", hex(&p), Address::new_from_array(p).is_on_curve());
    }
    println!("]");
}
