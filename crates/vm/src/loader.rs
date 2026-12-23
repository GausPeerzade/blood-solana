//! The loader and verifier agave runs when a program is deployed, with mainnet's active features.

use litesvm::LiteSVM;
use solana_program_runtime::{execution_budget::SVMTransactionExecutionBudget, invoke_context::InvokeContext, loaded_programs::ProgramRuntimeEnvironment};
use solana_sbpf::{elf::Executable, verifier::RequisiteVerifier};

/// The environment for new deployments: it refuses what older programs may still do.
fn environment() -> Result<ProgramRuntimeEnvironment, String> {
    let features = LiteSVM::mainnet_feature_set().runtime_features();
    solana_syscalls::create_program_runtime_environment(&features, &SVMTransactionExecutionBudget::new_with_defaults(false), true, false).map_err(|e| e.to_string())
}

/// Fails if a validator would refuse to deploy `program`.
pub fn accepts(program: &[u8]) -> Result<(), String> {
    let refused = |e: String| format!("the Solana loader refuses the program: {e}");
    let executable = Executable::<InvokeContext>::load(program, (*environment()?).clone()).map_err(|e| refused(e.to_string()))?;
    executable.verify::<RequisiteVerifier>().map_err(|e| refused(e.to_string()))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Registered, but not offered: the Rust calling convention of an invoke, and a deprecated sysvar.
    const LEFT_OUT: &[&str] = &["sol_invoke_signed_rust", "sol_get_fees_sysvar"];

    #[test]
    fn syscall_names_are_the_ones_mainnet_registers() {
        let environment = environment().unwrap();
        let mut registered: Vec<String> = environment.get_function_registry().iter().map(|(_, (name, _))| String::from_utf8_lossy(name).into_owned()).collect();
        registered.retain(|n| !LEFT_OUT.contains(&n.as_str()));
        registered.sort();
        // The list the tool builds with, read from its Blood source.
        let source = include_str!("../../../tools/sbpf/syscalls.blood");
        let (_, list) = source.split_once("pub const NAMES").unwrap();
        let (list, _) = list.split_once("\n]").unwrap();
        let names: Vec<&str> = list.split('"').skip(1).step_by(2).collect();
        assert_eq!(registered, names);
    }

    #[test]
    fn refuses_what_is_not_a_program() {
        assert!(accepts(b"not a program").is_err());
    }
}
