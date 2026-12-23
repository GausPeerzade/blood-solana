//! The support code a Blood program links on sBPF, as LLVM IR. Blood's own runtime is written for
//! hosted targets (threads, signals, `mmap`), so none of it is linked: these few functions stand
//! in for the parts generated code can reach. The allocator is deliberately absent, so a program
//! that allocates fails to link.

use crate::retarget::{DATALAYOUT, TRIPLE};
use crate::syscalls::hash;
use std::collections::BTreeMap;
use std::fmt::Write;

/// Definitions that must be visible to link-time optimization: they inline to nothing, or are the
/// cold ends of checks.
pub fn inlined(traps: &BTreeMap<String, String>) -> String {
    let mut ir = header();
    ir.push_str(
        &r#"
; Host thread state an export wrapper consults. Always zero: there is no host frame to restore.
@__bls_zero_tls = hidden constant [512 x i8] zeroinitializer, align 16
define hidden void @__blood_export_enter(ptr %frame, ptr %kind, i64 %n) alwaysinline nounwind { ret void }
define hidden void @__blood_export_leave(ptr %frame) alwaysinline nounwind { ret void }
define hidden void @__blood_blame(ptr %who, ptr %fn, i32 %site) alwaysinline nounwind { ret void }

define hidden i32 @__bls_memcmp(ptr %a, ptr %b, i64 %n) alwaysinline nounwind {
  %r = alloca i32, align 4
  store i32 0, ptr %r, align 4
  call void inttoptr (i64 u0x@MEMCMP to ptr)(ptr %a, ptr %b, i64 %n, ptr %r)
  %v = load i32, ptr %r, align 4
  ret i32 %v
}

; The SDK's working memory at the start of the heap, one pointer for all of it. The empty asm hides that
; the address is a constant. LLVM would otherwise build each address anew, and would not see that two
; constant addresses are different places.
define hidden ptr @__bls_slots() alwaysinline nounwind memory(none) {
  %p = call align 8 ptr asm "", "=r,0"(i64 12884901888) nounwind memory(none)
  ret ptr %p
}
define hidden i64 @__bls_slot(i64 %off) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %p = getelementptr i8, ptr %b, i64 %off
  %v = ptrtoint ptr %p to i64
  ret i64 %v
}
define hidden i8 @__bls_slot_load_u8(i64 %off) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %p = getelementptr i8, ptr %b, i64 %off
  %v = load i8, ptr %p, align 1
  ret i8 %v
}
define hidden i64 @__bls_slot_load_u64(i64 %off) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %p = getelementptr i8, ptr %b, i64 %off
  %v = load i64, ptr %p, align 1
  ret i64 %v
}
define hidden void @__bls_slot_store_u8(i64 %off, i8 %v) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %p = getelementptr i8, ptr %b, i64 %off
  store i8 %v, ptr %p, align 1
  ret void
}
define hidden void @__bls_slot_store_u16(i64 %off, i16 %v) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %p = getelementptr i8, ptr %b, i64 %off
  store i16 %v, ptr %p, align 1
  ret void
}
define hidden void @__bls_slot_store_u32(i64 %off, i32 %v) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %p = getelementptr i8, ptr %b, i64 %off
  store i32 %v, ptr %p, align 1
  ret void
}
define hidden void @__bls_slot_store_u64(i64 %off, i64 %v) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %p = getelementptr i8, ptr %b, i64 %off
  store i64 %v, ptr %p, align 1
  ret void
}

@.derived_marker = private unnamed_addr constant [21 x i8] c"ProgramDerivedAddress", align 1
define hidden i64 @__bls_derived_marker() alwaysinline nounwind memory(none) {
  ret i64 ptrtoint (ptr @.derived_marker to i64)
}

; A call's record of one account: its address in the meta at %meta, and at %info the fields of
; `SolAccountInfo` the runtime reads, which end before the flags and the rent epoch. %at is the account's
; header. One register steps through the header: the empty asm stops LLVM from computing each address
; from %at again, which takes a copy more.
define hidden void @__bls_slot_store_account(i64 %meta, i64 %info, i64 %at) alwaysinline nounwind {
  %b = call ptr @__bls_slots()
  %m = getelementptr i8, ptr %b, i64 %meta
  %i0 = getelementptr i8, ptr %b, i64 %info
  %i8 = getelementptr i8, ptr %i0, i64 8
  %i16 = getelementptr i8, ptr %i0, i64 16
  %i24 = getelementptr i8, ptr %i0, i64 24
  %i32 = getelementptr i8, ptr %i0, i64 32
  %h = inttoptr i64 %at to ptr
  %l = getelementptr i8, ptr %h, i64 80
  %len = load i64, ptr %l, align 8
  store i64 %len, ptr %i16, align 8
  %address = add i64 %at, 8
  store i64 %address, ptr %m, align 8
  store i64 %address, ptr %i0, align 8
  %a = call i64 asm "", "=r,0"(i64 %address) nounwind memory(none)
  %owner = add i64 %a, 32
  store i64 %owner, ptr %i32, align 8
  %o = call i64 asm "", "=r,0"(i64 %owner) nounwind memory(none)
  %lamports = add i64 %o, 32
  store i64 %lamports, ptr %i8, align 8
  %p = call i64 asm "", "=r,0"(i64 %lamports) nounwind memory(none)
  %data = add i64 %p, 16
  store i64 %data, ptr %i24, align 8
  ret void
}

; The 128-bit product of two u64s, from four 32-bit partial products. The empty asm hides one of them:
; LLVM would recognise the shape and call __multi3.
define hidden i128 @__bls_mul_wide(i128 %wa, i128 %wb) alwaysinline nounwind memory(none) {
  %a = trunc i128 %wa to i64
  %b = trunc i128 %wb to i64
  %a0 = and i64 %a, 4294967295
  %a1 = lshr i64 %a, 32
  %b0 = and i64 %b, 4294967295
  %b1 = lshr i64 %b, 32
  %p00 = mul i64 %a0, %b0
  %p10 = mul i64 %a1, %b0
  %p11 = mul i64 %a1, %b1
  %p01 = mul i64 %a0, %b1
  %q01 = call i64 asm "", "=r,0"(i64 %p01) nounwind memory(none)
  %c00 = lshr i64 %p00, 32
  %middle = add i64 %p10, %c00
  %ml = and i64 %middle, 4294967295
  %mh = lshr i64 %middle, 32
  %carry = add i64 %q01, %ml
  %ch = lshr i64 %carry, 32
  %h0 = add i64 %p11, %mh
  %hi = add i64 %h0, %ch
  %lo = mul i64 %a, %b
  %whi = zext i64 %hi to i128
  %wlo = zext i64 %lo to i128
  %top = shl i128 %whi, 64
  %r = or disjoint i128 %top, %wlo
  ret i128 %r
}

; Checked u64 multiply. The backend would widen to 128 bits and call __multi3; one division
; decides the same question in 4 to 6 units. The empty asm stops LLVM from recognising the idiom
; and turning it back. A constant operand divides at compile time.
declare i1 @llvm.is.constant.i64(i64)
define hidden { i64, i1 } @__bls_umulo(i64 %a, i64 %b) alwaysinline nounwind memory(none) {
  %bc = call i1 @llvm.is.constant.i64(i64 %b)
  br i1 %bc, label %swap, label %go
swap:
  br label %go
go:
  %x = phi i64 [ %a, %0 ], [ %b, %swap ]
  %y = phi i64 [ %b, %0 ], [ %a, %swap ]
  %p = mul i64 %a, %b
  %z = icmp eq i64 %x, 0
  br i1 %z, label %none, label %divide
divide:
  %max = udiv i64 -1, %x
  %xc = call i1 @llvm.is.constant.i64(i64 %x)
  br i1 %xc, label %plain, label %opaque
opaque:
  %hidden = call i64 asm "", "=r,0"(i64 %max) nounwind memory(none)
  br label %plain
plain:
  %limit = phi i64 [ %max, %divide ], [ %hidden, %opaque ]
  %over = icmp ugt i64 %y, %limit
  br label %none
none:
  %o = phi i1 [ false, %go ], [ %over, %plain ]
  %r0 = insertvalue { i64, i1 } poison, i64 %p, 0
  %r1 = insertvalue { i64, i1 } %r0, i1 %o, 1
  ret { i64, i1 } %r1
}

"#
        .replace("@MEMCMP", &format!("{:08X}", hash("sol_memcmp_"))),
    );
    for (name, params) in traps {
        let text = format!("blood trap: {}", name.trim_start_matches("__blood_trap_").replace('_', " "));
        let args = params
            .split(", ")
            .filter(|p| !p.is_empty())
            .enumerate()
            .map(|(i, ty)| format!("{ty} %a{i}"))
            .collect::<Vec<_>>()
            .join(", ");
        write!(
            ir,
            "@.msg.{name} = private unnamed_addr constant [{len} x i8] c\"{text}\", align 1\n\
             define hidden void @{name}({args}) cold noreturn noinline nounwind {{\n  \
             call void inttoptr (i64 u0x{log:08X} to ptr)(ptr @.msg.{name}, i64 {len})\n  \
             call void inttoptr (i64 u0x{abort:08X} to ptr)()\n  unreachable\n}}\n",
            len = text.len(),
            log = hash("sol_log_"),
            abort = hash("abort"),
        )
        .unwrap();
    }
    ir
}

/// Functions the backend itself calls. They are compiled apart from the program and linked after
/// optimization, because calls to them do not exist until instruction selection.
pub fn libcalls() -> String {
    let mut ir = header();
    let call = |name: &str| format!("inttoptr (i64 u0x{:08X} to ptr)", hash(name));
    write!(
        ir,
        r#"
define hidden ptr @memcpy(ptr %d, ptr %s, i64 %n) nounwind "no-builtins" {{
  call void {memcpy}(ptr %d, ptr %s, i64 %n)
  ret ptr %d
}}
define hidden ptr @memmove(ptr %d, ptr %s, i64 %n) nounwind "no-builtins" {{
  call void {memmove}(ptr %d, ptr %s, i64 %n)
  ret ptr %d
}}
define hidden ptr @memset(ptr %d, i32 %c, i64 %n) nounwind "no-builtins" {{
  %b = trunc i32 %c to i8
  call void {memset}(ptr %d, i8 zeroext %b, i64 %n)
  ret ptr %d
}}
define hidden signext i32 @memcmp(ptr %a, ptr %b, i64 %n) nounwind "no-builtins" {{
  %r = alloca i32, align 4
  store i32 0, ptr %r, align 4
  call void {memcmp}(ptr %a, ptr %b, i64 %n, ptr %r)
  %v = load i32, ptr %r, align 4
  ret i32 %v
}}
define hidden void @abort() cold noreturn nounwind "no-builtins" {{
  call void {abort}()
  unreachable
}}

; (al + ah * 2^64) * (bl + bh * 2^64) mod 2^128, from four 32-bit partial products. LLVM knows this
; shape and would turn it back into a 128-bit multiply, which is a call to __multi3: itself. The empty
; asm hides one partial product from it.
define hidden {{ i64, i64 }} @__multi3(i64 %al, i64 %ah, i64 %bl, i64 %bh) nounwind memory(none) "no-builtins" {{
  %a0 = and i64 %al, 4294967295
  %a1 = lshr i64 %al, 32
  %b0 = and i64 %bl, 4294967295
  %b1 = lshr i64 %bl, 32
  %p00 = mul i64 %a0, %b0
  %p01v = mul i64 %a0, %b1
  %p01 = call i64 asm "", "=r,0"(i64 %p01v) nounwind memory(none)
  %p10 = mul i64 %a1, %b0
  %p11 = mul i64 %a1, %b1
  %c0 = lshr i64 %p00, 32
  %m0 = add i64 %p10, %c0
  %m0l = and i64 %m0, 4294967295
  %m0h = lshr i64 %m0, 32
  %m1 = add i64 %p01, %m0l
  %m1h = lshr i64 %m1, 32
  %lo = mul i64 %al, %bl
  %h0 = add i64 %p11, %m0h
  %h1 = add i64 %h0, %m1h
  %x0 = mul i64 %ah, %bl
  %x1 = mul i64 %al, %bh
  %h2 = add i64 %h1, %x0
  %hi = add i64 %h2, %x1
  %r0 = insertvalue {{ i64, i64 }} poison, i64 %lo, 0
  %r1 = insertvalue {{ i64, i64 }} %r0, i64 %hi, 1
  ret {{ i64, i64 }} %r1
}}

; Signed division truncates toward zero. Blood checks for a zero divisor and MIN / -1 first.
define hidden i64 @__divdi3(i64 %a, i64 %b) nounwind memory(none) "no-builtins" {{
  %sa = ashr i64 %a, 63
  %sb = ashr i64 %b, 63
  %xa = xor i64 %a, %sa
  %ua = sub i64 %xa, %sa
  %xb = xor i64 %b, %sb
  %ub = sub i64 %xb, %sb
  %q = udiv i64 %ua, %ub
  %s = xor i64 %sa, %sb
  %xq = xor i64 %q, %s
  %r = sub i64 %xq, %s
  ret i64 %r
}}
define hidden i64 @__moddi3(i64 %a, i64 %b) nounwind memory(none) "no-builtins" {{
  %sa = ashr i64 %a, 63
  %sb = ashr i64 %b, 63
  %xa = xor i64 %a, %sa
  %ua = sub i64 %xa, %sa
  %xb = xor i64 %b, %sb
  %ub = sub i64 %xb, %sb
  %q = urem i64 %ua, %ub
  %xq = xor i64 %q, %sa
  %r = sub i64 %xq, %sa
  ret i64 %r
}}
"#,
        memcpy = call("sol_memcpy_"),
        memmove = call("sol_memmove_"),
        memset = call("sol_memset_"),
        memcmp = call("sol_memcmp_"),
        abort = call("abort"),
    )
    .unwrap();
    ir
}

fn header() -> String {
    format!("target datalayout = \"{DATALAYOUT}\"\ntarget triple = \"{TRIPLE}\"\n")
}

/// The v3 image layout: read-only data at 0, code at 4 GiB, and nothing writable. `BYTE(0)` keeps
/// real constants off address 0. Blood aligns functions with loops to 64 bytes; `SUBALIGN` removes the
/// padding, which the VM would read as an invalid instruction.
pub const LINKER_SCRIPT: &str = "\
SECTIONS
{
  .rodata 0x000000000 : SUBALIGN(8) { BYTE(0); *(.rodata*) *(.data.rel.ro*) . = ALIGN(8); } :rodata
  .text 0x100000000 : SUBALIGN(8) { *(.text*) } :text
  /DISCARD/ : { *(.comment*) *(.eh_frame*) *(*hash*) *(.bss*) *(.data*) *(.rel.dyn*) *(.dynamic) *(.dynsym) *(.dynstr) }
}
PHDRS { rodata PT_LOAD FLAGS(4); text PT_LOAD FLAGS(1); other PT_NULL FLAGS(0); }
";

pub const EXPORTS: &str = "{ global: entrypoint; local: *; };\n";
