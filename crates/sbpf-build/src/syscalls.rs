//! The syscalls a mainnet program can call, and the murmur3 hash sBPF v3 calls them by.

/// Every syscall a program may name: those agave 4.3 registers with mainnet's active features, less
/// the Rust-only and deprecated ones. The command-line tool's tests compare this list with agave's.
/// Anything else is refused at build time, because the VM's verifier does not reject an unknown hash
/// until the call executes.
pub const NAMES: &[&str] = &[
    "abort",
    "sol_alt_bn128_compression",
    "sol_alt_bn128_group_op",
    "sol_create_program_address",
    "sol_curve_decompress",
    "sol_curve_group_op",
    "sol_curve_multiscalar_mul",
    "sol_curve_pairing_map",
    "sol_curve_validate_point",
    "sol_get_clock_sysvar",
    "sol_get_epoch_rewards_sysvar",
    "sol_get_epoch_schedule_sysvar",
    "sol_get_epoch_stake",
    "sol_get_last_restart_slot",
    "sol_get_processed_sibling_instruction",
    "sol_get_rent_sysvar",
    "sol_get_return_data",
    "sol_get_stack_height",
    "sol_get_sysvar",
    "sol_invoke_signed_c",
    "sol_keccak256",
    "sol_log_",
    "sol_log_64_",
    "sol_log_compute_units_",
    "sol_log_data",
    "sol_log_pubkey",
    "sol_memcmp_",
    "sol_memcpy_",
    "sol_memmove_",
    "sol_memset_",
    "sol_panic_",
    "sol_poseidon",
    "sol_secp256k1_recover",
    "sol_set_return_data",
    "sol_sha256",
    "sol_sha512",
    "sol_try_find_program_address",
];

/// murmur3_32 with seed 0.
pub fn hash(name: &str) -> u32 {
    let data = name.as_bytes();
    let mix = |k: u32| k.wrapping_mul(0xcc9e_2d51).rotate_left(15).wrapping_mul(0x1b87_3593);
    let mut h = 0u32;
    let mut words = data.chunks_exact(4);
    for w in &mut words {
        h ^= mix(u32::from_le_bytes([w[0], w[1], w[2], w[3]]));
        h = h.rotate_left(13).wrapping_mul(5).wrapping_add(0xe654_6b64);
    }
    let tail = words.remainder();
    if !tail.is_empty() {
        h ^= mix(tail.iter().rev().fold(0, |k, b| (k << 8) | u32::from(*b)));
    }
    h ^= data.len() as u32;
    h = (h ^ (h >> 16)).wrapping_mul(0x85eb_ca6b);
    h = (h ^ (h >> 13)).wrapping_mul(0xc2b2_ae35);
    h ^ (h >> 16)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Published hashes, so a wrong mix cannot pass by agreeing with itself.
    #[test]
    fn matches_known_hashes() {
        for (name, want) in [
            ("abort", 0xb6fc_1a11),
            ("sol_panic_", 0x6860_93bb),
            ("sol_log_", 0x2075_59bd),
            ("sol_log_64_", 0x5c2a_3178),
            ("sol_memcpy_", 0x717c_c4a3),
            ("sol_invoke_signed_c", 0xa22b_9c85),
            ("sol_try_find_program_address", 0x4850_4a38),
            ("sol_get_sysvar", 0x13c1_b505),
        ] {
            assert_eq!(hash(name), want, "{name}");
        }
    }

    #[test]
    fn names_are_sorted_and_hashes_unique() {
        assert!(NAMES.windows(2).all(|w| w[0] < w[1]));
        let mut hashes: Vec<u32> = NAMES.iter().map(|n| hash(n)).collect();
        hashes.sort_unstable();
        hashes.dedup();
        assert_eq!(hashes.len(), NAMES.len());
    }
}
