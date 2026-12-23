//! Exact 128-bit intermediate arithmetic. `u128` gives the same answers, but its division is a loop
//! in software that takes hundreds of units, while one 64-bit division takes one.
use crate::ensure;
use pinocchio::{error::ProgramError, hint::cold_path};

const LOW: u64 = 0xffff_ffff;

/// `floor(a * b / d)`. Fails when `d` is 0 or the answer does not fit in 64 bits. All of these fold
/// what a constant argument settles, so they always inline.
#[inline(always)]
pub fn mul_div(a: u64, b: u64, d: u64) -> Result<u64, ProgramError> {
    ensure!(d != 0, ProgramError::ArithmeticOverflow);
    if (a | b) >> 32 == 0 {
        return Ok(a.wrapping_mul(b) / d);
    }
    let (hi, lo) = wide_mul(a, b);
    if hi == 0 {
        return Ok(lo / d);
    }
    ensure!(hi < d, ProgramError::ArithmeticOverflow);
    Ok(if d >> 32 == 0 { short_div(hi, lo, d) } else { wide_div(hi, lo, d) })
}

/// `floor(a * b / D)`, for a `D` that is a power of two times less than 2^32.
#[inline(always)]
pub fn mul_div_by<const D: u64>(a: u64, b: u64) -> Result<u64, ProgramError> {
    let (hi, lo) = wide_mul(a, b);
    div_by::<D>(hi, lo)
}

/// `ceil(a * b / D)`, likewise: use it where rounding must favour the program.
#[inline(always)]
pub fn mul_div_up_by<const D: u64>(a: u64, b: u64) -> Result<u64, ProgramError> {
    let (hi, lo) = wide_mul(a, b);
    let raised = lo.wrapping_add(D - 1);
    div_by::<D>(hi + u64::from(raised < lo), raised)
}

#[inline(always)]
fn div_by<const D: u64>(hi: u64, lo: u64) -> Result<u64, ProgramError> {
    if hi == 0 {
        return Ok(lo / D);
    }
    ensure!(hi < D, ProgramError::ArithmeticOverflow);
    // Dividing by the power of two first leaves a divisor of 32 bits.
    let shift = const { D.trailing_zeros() };
    let odd = const {
        assert!((D >> D.trailing_zeros()) >> 32 == 0);
        D >> D.trailing_zeros()
    };
    let lo = if shift == 0 { lo } else { (hi << (64 - shift)) | (lo >> shift) };
    Ok(short_div(hi >> shift, lo, odd))
}

/// `a + b`, or an error. `checked_add` compiles to several units more.
#[inline(always)]
pub fn sum(a: u64, b: u64) -> Result<u64, ProgramError> {
    ensure!(a <= !b, ProgramError::ArithmeticOverflow);
    Ok(a.wrapping_add(b))
}

/// The 128-bit product, high half first.
#[inline(always)]
fn wide_mul(a: u64, b: u64) -> (u64, u64) {
    static MASK: u64 = LOW;
    // SAFETY: it is a static. The compiler must not know the value: it would see that this is a wide
    // multiplication and call the software one for 128 bits by 128, which costs twice as much.
    let low = unsafe { core::ptr::read_volatile(&raw const MASK) };
    let (a1, a0) = (a >> 32, a & low);
    let (b1, b0) = (b >> 32, b & low);
    let middle = a1 * b0 + ((a0 * b0) >> 32);
    let carry = a0 * b1 + (middle & low);
    (a1 * b1 + (middle >> 32) + (carry >> 32), a.wrapping_mul(b))
}

/// `(hi * 2^64 + lo) / d` for `hi < d < 2^32`: long division with two
/// 32-bit digits.
#[inline(always)]
fn short_div(hi: u64, lo: u64, d: u64) -> u64 {
    let high = (hi << 32) | (lo >> 32);
    let low = ((high % d) << 32) | (lo & LOW);
    ((high / d) << 32) | (low / d)
}

/// `(hi * 2^64 + lo) / d` for `hi < d` and `d >= 2^32`: Knuth's algorithm D with two 32-bit digits.
#[inline(never)]
fn wide_div(hi: u64, lo: u64, d: u64) -> u64 {
    let shift = d.leading_zeros();
    let d = d << shift;
    // `>> 1` first, because a shift by 64 is not one by 0.
    let high = (hi << shift) | ((lo >> 1) >> (63 - shift));
    let low = lo << shift;
    let q1 = digit(high, low >> 32, d);
    let middle = ((high << 32) | (low >> 32)).wrapping_sub(q1.wrapping_mul(d));
    (q1 << 32) | digit(middle, low & LOW, d)
}

/// One quotient digit of `(high, next) / d`. The estimate is at most 2 too large.
#[inline(always)]
fn digit(high: u64, next: u64, d: u64) -> u64 {
    let (d1, d0) = (d >> 32, d & LOW);
    let mut q = high / d1;
    let mut r = high % d1;
    while q >> 32 != 0 || q * d0 > (r << 32 | next) {
        cold_path();
        q -= 1;
        r += d1;
        if r >> 32 != 0 {
            break;
        }
    }
    q
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Numbers of every size, with the edges where digits carry.
    fn number(seed: &mut u64) -> u64 {
        *seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        let x = *seed ^ (*seed >> 33);
        let kept = u64::MAX >> (x % 64);
        match (x >> 6) % 5 {
            0 => kept,
            1 => kept ^ (x >> 32) % 3,
            2 => (kept >> 1) + 1,
            _ => seed.rotate_left(17) & kept,
        }
    }

    fn agrees(got: Result<u64, ProgramError>, want: Option<u128>) {
        assert_eq!(got.ok(), want.and_then(|q| u64::try_from(q).ok()));
    }

    fn agrees_by<const D: u64>(a: u64, b: u64) {
        let p = u128::from(a) * u128::from(b);
        agrees(mul_div_by::<D>(a, b), Some(p / u128::from(D)));
        agrees(mul_div_up_by::<D>(a, b), Some(p.div_ceil(u128::from(D))));
    }

    #[test]
    fn matches_u128() {
        let mut seed = 1;
        for _ in 0..3_000_000 {
            let (a, b, d) = (number(&mut seed), number(&mut seed), number(&mut seed));
            agrees(mul_div(a, b, d), (u128::from(a) * u128::from(b)).checked_div(u128::from(d)));
            agrees_by::<10_000>(a, b);
            agrees_by::<31_536_000>(a, b);
            agrees_by::<1_000_000_000>(a, b);
            agrees_by::<1_000_000_000_000>(a, b);
            agrees_by::<0xffff_ffff>(a, b);
            agrees(sum(a, b), Some(u128::from(a) + u128::from(b)));
        }
    }
}
