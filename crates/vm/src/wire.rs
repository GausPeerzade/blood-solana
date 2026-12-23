//! Little-endian numbers, and byte strings and lists that start with a `u32` count.

pub struct Reader<'a>(&'a [u8]);

type Result<T> = std::result::Result<T, String>;

impl<'a> Reader<'a> {
    pub fn new(bytes: &'a [u8]) -> Self {
        Reader(bytes)
    }

    fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        let (taken, rest) = self.0.split_at_checked(n).ok_or("a message is too short")?;
        self.0 = rest;
        Ok(taken)
    }

    pub fn array<const N: usize>(&mut self) -> Result<[u8; N]> {
        Ok(self.take(N)?.try_into().unwrap())
    }

    pub fn u8(&mut self) -> Result<u8> {
        Ok(self.array::<1>()?[0])
    }

    pub fn u64(&mut self) -> Result<u64> {
        self.array().map(u64::from_le_bytes)
    }

    fn count(&mut self) -> Result<usize> {
        Ok(u32::from_le_bytes(self.array()?) as usize)
    }

    pub fn bytes(&mut self) -> Result<&'a [u8]> {
        let n = self.count()?;
        self.take(n)
    }

    /// A byte that says whether there is one, and the value.
    pub fn option<T>(&mut self, read: impl FnOnce(&mut Self) -> Result<T>) -> Result<Option<T>> {
        if self.u8()? == 0 { Ok(None) } else { read(self).map(Some) }
    }

    pub fn list<T>(&mut self, mut read: impl FnMut(&mut Self) -> Result<T>) -> Result<Vec<T>> {
        (0..self.count()?).map(|_| read(self)).collect()
    }

    pub fn end(self) -> Result<()> {
        if self.0.is_empty() { Ok(()) } else { Err("a message is too long".into()) }
    }
}

#[derive(Default)]
pub struct Writer(pub Vec<u8>);

impl Writer {
    pub fn u8(&mut self, v: u8) {
        self.0.push(v);
    }

    pub fn u64(&mut self, v: u64) {
        self.0.extend(v.to_le_bytes());
    }

    pub fn count(&mut self, n: usize) {
        self.0.extend((n as u32).to_le_bytes());
    }

    pub fn bytes(&mut self, b: &[u8]) {
        self.count(b.len());
        self.0.extend(b);
    }

    pub fn str(&mut self, s: &str) {
        self.bytes(s.as_bytes());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_what_was_written_and_refuses_less_or_more() {
        let mut w = Writer::default();
        w.u8(7);
        w.u64(1 << 40);
        w.str("abc");
        let read = |b: &[u8]| -> Result<(u8, u64, Vec<u8>)> {
            let mut r = Reader::new(b);
            let got = (r.u8()?, r.u64()?, r.bytes()?.to_vec());
            r.end()?;
            Ok(got)
        };
        assert_eq!(read(&w.0), Ok((7, 1 << 40, b"abc".to_vec())));
        for n in 0..w.0.len() {
            assert!(read(&w.0[..n]).is_err());
        }
        w.u8(0);
        assert!(read(&w.0).is_err());
    }
}
