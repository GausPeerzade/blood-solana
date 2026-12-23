# Research notes

Working notes from 2026-12-23, kept as they were written: a record of how decisions were made, not a description of the code as it is now. They cite the exact sources and say which
claims were measured. `$WORK` is a folder of the machine the work was done on, which is not in this repository. Where a
note and `../architecture.md` differ, `architecture.md` is newer.

- `compiler-internals.md`: Blood 0.0.19 from source to LLVM IR, and what an sBPF target touches.
- `sbpf-target.md`: sBPF versions, the loader, the VM, syscall costs and LLVM's sBPF backend.
- `address-lowering.md`: letting the compiler take the address of a record on the stack, and why the SDK does not.
- `sbpf-target-patch.md`: the compiler patch in `../../patches/`, what it does and how it was tested.
