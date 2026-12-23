# Addresses of locals, by the compiler

Notes from 2026-12-23. An earlier prototype of this project, which is not in this repository, tried another way to build the records of a call,
and these are its results. They were read and not measured again here. Its numbers belong to its own programs and cannot be compared with
the ones in `bench/`.

## The question

A call of another program takes records that point at each other, so a program needs addresses as numbers. Blood has no way to
take the address of a local. This SDK keeps the records in fixed places at the start of the heap, and `tools/sbpf/runtime.blood`
says in LLVM IR where those are. Can the compiler give the address of a record on the stack instead?

## What was tried

Blood 0.0.19 has an intrinsic for this, `atomic_addr`, which only its standard library may name. The prototype compiled with
a standard library that has one more module, which binds it for two fixed records. The compiler itself was not changed.

- It works. The IR has a plain `ptrtoint` of the local, and the program passed the prototype's tests.
- It is not cheaper. A plain call came out as the same bytes as with a helper written in IR, and a token transfer cost 4 units
  more.
- It is not safe on its own. The result is a number, so nothing stops it from outliving the record. The prototype had to read each record
  again after the call, so that LLVM would keep it.
- The compiler did not ask for `std.Unsafe` when the module's own declaration left it out, although its table of intrinsics
  says so. The declaration must name it.
- A pointer that may be null must be `Option<Ptr<T>>`. A `Ptr` made from 0 traps.

## Decision

Not adopted. It would mean shipping a changed standard library, for no units. The fixed places also make an older record that is used
after a newer one trap, which addresses of locals would not.

It becomes worth another look if a call needs more than the 32 accounts and 4 KiB that the fixed places hold, or when Blood gets a target
for sBPF (see `sbpf-target-patch.md`), where the compiler could know how long such a record must live.
