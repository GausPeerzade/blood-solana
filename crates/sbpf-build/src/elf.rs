//! Reads back what was built. The VM's own verifier accepts a call to an unknown syscall hash and
//! a call into the middle of nowhere until it executes one, so the build checks them here.

use crate::syscalls;
use std::fmt;

const TEXT_BASE: u64 = 0x1_0000_0000;
const CALL_IMM: u8 = 0x85;
const LDDW: u8 = 0x18;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Image {
    pub file_bytes: usize,
    pub rodata_bytes: u64,
    /// Instructions in the image; a 16-byte `lddw` counts once, as the VM meters it.
    pub instructions: usize,
    pub syscalls: Vec<&'static str>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct BadImage(pub String);

impl fmt::Display for BadImage {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "not a valid sBPF v3 program: {}", self.0)
    }
}

impl std::error::Error for BadImage {}

fn bad<T>(why: impl Into<String>) -> Result<T, BadImage> {
    Err(BadImage(why.into()))
}

fn word<const N: usize>(b: &[u8], at: usize) -> Result<[u8; N], BadImage> {
    let end = at.checked_add(N).filter(|e| *e <= b.len());
    match end {
        Some(end) => Ok(b[at..end].try_into().unwrap()),
        None => bad("truncated file"),
    }
}
fn u16_at(b: &[u8], at: usize) -> Result<u16, BadImage> { Ok(u16::from_le_bytes(word(b, at)?)) }
fn u32_at(b: &[u8], at: usize) -> Result<u32, BadImage> { Ok(u32::from_le_bytes(word(b, at)?)) }
fn u64_at(b: &[u8], at: usize) -> Result<u64, BadImage> { Ok(u64::from_le_bytes(word(b, at)?)) }

pub fn inspect(b: &[u8]) -> Result<Image, BadImage> {
    if b.get(..6) != Some(b"\x7fELF\x02\x01") {
        return bad("not a 64-bit little-endian ELF file");
    }
    if u16_at(b, 16)? != 3 {
        return bad("not a shared object");
    }
    if u16_at(b, 18)? != 247 {
        return bad(format!("machine is {}, and the v3 loader takes only 247 (BPF)", u16_at(b, 18)?));
    }
    if u32_at(b, 48)? != 3 {
        return bad(format!("sBPF version is {}, not 3", u32_at(b, 48)?));
    }
    let entry = u64_at(b, 24)?;
    let phoff = usize::try_from(u64_at(b, 32)?).map_err(|_| BadImage("program header offset".into()))?;
    let (mut text, mut rodata_bytes) = (None, 0);
    for i in 0..usize::from(u16_at(b, 56)?) {
        let p = phoff + i * 56;
        if u32_at(b, p)? != 1 {
            continue;
        }
        let (flags, off, vaddr) = (u32_at(b, p + 4)?, u64_at(b, p + 8)?, u64_at(b, p + 16)?);
        let (filesz, memsz) = (u64_at(b, p + 32)?, u64_at(b, p + 40)?);
        if filesz != memsz {
            return bad("a segment needs zeroed memory, so the program has writable globals");
        }
        match flags {
            4 if vaddr == 0 => rodata_bytes = filesz,
            1 if vaddr == TEXT_BASE && text.is_none() => text = Some((off as usize, filesz as usize)),
            _ => return bad(format!("unexpected segment at {vaddr:#x} with flags {flags}")),
        }
    }
    let Some((off, len)) = text else { return bad("no code segment") };
    let Some(code) = off.checked_add(len).and_then(|end| b.get(off..end)) else { return bad("truncated code") };
    if len == 0 || len % 8 != 0 {
        return bad("code is not whole instructions");
    }
    let slots = len / 8;
    if entry < TEXT_BASE || (entry - TEXT_BASE) % 8 != 0 || (entry - TEXT_BASE) / 8 >= slots as u64 {
        return bad("entry point is outside the code");
    }
    let mut image = Image { file_bytes: b.len(), rodata_bytes, instructions: 0, syscalls: Vec::new() };
    let mut second_half = vec![false; slots];
    let mut targets = Vec::new();
    let mut pc = 0;
    while pc < slots {
        let ins = &code[pc * 8..pc * 8 + 8];
        let imm = i32::from_le_bytes(ins[4..8].try_into().unwrap());
        image.instructions += 1;
        match (ins[0], ins[1] >> 4) {
            (LDDW, _) => {
                if pc + 1 >= slots {
                    return bad("code ends inside a 64-bit load");
                }
                second_half[pc + 1] = true;
                pc += 1;
            }
            (CALL_IMM, 0) => {
                let Some(name) = syscalls::NAMES.iter().find(|n| syscalls::hash(n) == imm as u32) else {
                    return bad(format!("instruction {pc} calls unknown syscall {:#010x}", imm as u32));
                };
                if !image.syscalls.contains(name) {
                    image.syscalls.push(name);
                }
            }
            (CALL_IMM, _) => targets.push((pc, pc as i64 + 1 + i64::from(imm))),
            _ => {}
        }
        pc += 1;
    }
    for (pc, to) in targets {
        // `call -1` is what an unresolved symbol turns into: an instruction that calls itself.
        if to == pc as i64 || to < 0 || to >= slots as i64 || second_half[to as usize] {
            return bad(format!("instruction {pc} calls {to}, which is not a function"));
        }
    }
    image.syscalls.sort_unstable();
    Ok(image)
}

/// The sBPF version of any program, not only v3.
pub fn version(b: &[u8]) -> Result<u32, BadImage> {
    u32_at(b, 48)
}

/// Instructions in the code of any version, for comparing programs this crate did not build.
pub fn count_instructions(b: &[u8]) -> Result<usize, BadImage> {
    let phoff = u64_at(b, 32)? as usize;
    for i in 0..usize::from(u16_at(b, 56)?) {
        let p = phoff + i * 56;
        if u32_at(b, p)? != 1 || u32_at(b, p + 4)? & 1 == 0 {
            continue;
        }
        let (off, len) = (u64_at(b, p + 8)? as usize, u64_at(b, p + 32)? as usize);
        let Some(code) = off.checked_add(len).and_then(|end| b.get(off..end)) else { return bad("truncated code") };
        // The second half of a 64-bit load has opcode 0, which no real instruction has.
        return Ok(code.chunks_exact(8).filter(|ins| ins[0] != 0).count());
    }
    bad("no code segment")
}

/// The largest frame in an object compiled with `-fstack-size-section`, in bytes.
pub fn largest_frame(object: &[u8]) -> Result<u64, BadImage> {
    let shoff = u64_at(object, 40)? as usize;
    let (entsize, count, names) = (u16_at(object, 58)? as usize, u16_at(object, 60)? as usize, u16_at(object, 62)? as usize);
    let section = |i: usize| -> Result<(usize, usize, usize), BadImage> {
        let s = shoff + i * entsize;
        Ok((u32_at(object, s)? as usize, u64_at(object, s + 24)? as usize, u64_at(object, s + 32)? as usize))
    };
    let (_, strings, _) = section(names)?;
    let mut largest = 0;
    for i in 0..count {
        let (name, off, size) = section(i)?;
        if object.get(strings + name..).is_none_or(|n| !n.starts_with(b".stack_sizes\0")) {
            continue;
        }
        let Some(mut rows) = off.checked_add(size).and_then(|end| object.get(off..end)) else { return bad("truncated section") };
        while rows.len() > 8 {
            rows = &rows[8..]; // the function's address
            let (mut value, mut shift) = (0u64, 0);
            loop {
                let Some((byte, rest)) = rows.split_first() else { return bad("truncated stack size") };
                rows = rest;
                value |= u64::from(byte & 0x7f).checked_shl(shift).unwrap_or(0);
                shift += 7;
                if byte & 0x80 == 0 {
                    break;
                }
            }
            largest = largest.max(value);
        }
    }
    Ok(largest)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn image(code: &[[u8; 8]]) -> Vec<u8> {
        let mut b = vec![0u8; 64 + 56];
        b[..6].copy_from_slice(b"\x7fELF\x02\x01");
        b[16] = 3;
        b[18] = 247;
        b[24..32].copy_from_slice(&TEXT_BASE.to_le_bytes());
        b[32] = 64;
        b[48] = 3;
        b[56] = 1;
        let len = (code.len() * 8) as u64;
        b[64] = 1;
        b[68] = 1;
        b[72..80].copy_from_slice(&120u64.to_le_bytes());
        b[80..88].copy_from_slice(&TEXT_BASE.to_le_bytes());
        b[96..104].copy_from_slice(&len.to_le_bytes());
        b[104..112].copy_from_slice(&len.to_le_bytes());
        b.extend(code.iter().flatten());
        b
    }
    const EXIT: [u8; 8] = [0x95, 0, 0, 0, 0, 0, 0, 0];
    fn call(src: u8, imm: u32) -> [u8; 8] {
        let i = imm.to_le_bytes();
        [CALL_IMM, src << 4, 0, 0, i[0], i[1], i[2], i[3]]
    }

    #[test]
    fn reads_a_small_program() {
        let got = inspect(&image(&[call(0, 0x2075_59bd), [LDDW, 0, 0, 0, 1, 0, 0, 0], [0; 8], EXIT])).unwrap();
        assert_eq!((got.instructions, got.syscalls), (3, vec!["sol_log_"]));
    }

    #[test]
    fn refuses_unresolved_and_unknown_calls() {
        assert!(inspect(&image(&[call(1, u32::MAX), EXIT])).unwrap_err().0.contains("not a function"));
        assert!(inspect(&image(&[call(0, 7), EXIT])).unwrap_err().0.contains("unknown syscall"));
    }

    #[test]
    fn refuses_other_versions_machines_and_garbage() {
        let mut b = image(&[EXIT]);
        b[48] = 0;
        assert!(inspect(&b).is_err());
        b[48] = 3;
        b[18] = 7;
        b[19] = 1;
        assert!(inspect(&b).is_err());
        assert!(inspect(b"").is_err());
        let whole = image(&[EXIT]);
        for n in 0..whole.len() {
            assert!(inspect(&whole[..n]).is_err(), "accepted {n} of {} bytes", whole.len());
        }
    }
}
