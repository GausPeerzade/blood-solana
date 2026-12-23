//! Memory a program really uses, from the registers the VM recorded at each instruction.

use crate::scenario::{Case, PROGRAM};
use litesvm::{InvocationInspectCallback, LiteSVM};
use solana_program_runtime::invoke_context::InvokeContext;
use solana_transaction::sanitized::SanitizedTransaction;
use solana_transaction_context::IndexOfAccount;
use std::collections::BTreeSet;
use std::sync::{Arc, Mutex};

#[derive(Default, Clone, Copy)]
pub struct Memory {
    /// Bytes the program's own instructions wrote, in whole words. What a syscall writes for it,
    /// such as a derived address, is not seen.
    pub stack: u64,
    pub heap: u64,
    /// Instructions the program itself ran, one unit each. The rest of a case's units is what the
    /// runtime charges for syscalls and what callees use, which no compiler or SDK can change.
    pub own_units: u64,
}

const STACK: u64 = 0x2_0000_0000;
const HEAP: u64 = 0x3_0000_0000;
const INPUT: u64 = 0x4_0000_0000;

struct Watch(Arc<Mutex<Memory>>);

/// The size of a store, or `None` for any other instruction.
fn store_size(opcode: u8) -> Option<u64> {
    match opcode {
        0x72 | 0x73 => Some(1),
        0x6a | 0x6b => Some(2),
        0x62 | 0x63 => Some(4),
        0x7a | 0x7b => Some(8),
        _ => None,
    }
}

impl InvocationInspectCallback for Watch {
    fn before_invocation(&self, _: &LiteSVM, _: &SanitizedTransaction, _: &[IndexOfAccount], _: &mut InvokeContext, _: bool) {}

    fn after_invocation(&self, _: &LiteSVM, _: &SanitizedTransaction, _: &[IndexOfAccount], context: &InvokeContext, _: bool) {
        context.iterate_vm_traces(&|instruction, executable, trace| {
            if instruction.get_program_key().map(|k| k.to_bytes()) != Ok(PROGRAM) {
                return; // a callee, the same one for every implementation
            }
            let (_, text) = executable.get_text_bytes();
            let mut words = BTreeSet::new();
            for registers in trace {
                let at = registers[11] as usize * 8;
                let Some(ins) = text.get(at..at + 8) else { continue };
                let Some(size) = store_size(ins[0]) else { continue };
                let offset = i64::from(i16::from_le_bytes([ins[2], ins[3]]));
                let to = registers[usize::from(ins[1] & 0xf)].wrapping_add_signed(offset);
                words.extend(to / 8..=(to + size - 1) / 8);
            }
            let bytes = |from: u64, to: u64| words.range(from / 8..to / 8).count() as u64 * 8;
            *self.0.lock().unwrap() = Memory { stack: bytes(STACK, HEAP), heap: bytes(HEAP, INPUT), own_units: trace.len() as u64 };
        });
    }
}

/// Runs a case again with tracing. The compute units of a traced run are the same but not used.
pub fn memory(case: &Case, program: &[u8]) -> Result<Memory, String> {
    let seen = Arc::new(Mutex::new(Memory::default()));
    let mut svm = LiteSVM::new_debuggable(true);
    svm.set_invocation_inspect_callback(Watch(seen.clone()));
    let program = sbpf_build::elf::with_sections(program).map_err(|e| e.to_string())?;
    case.run_on(&program, svm)?;
    let memory = *seen.lock().unwrap();
    Ok(memory)
}
