//! Finds the pinned compilers. `scripts/setup.sh` installs both and checks their SHA-256.

use std::path::{Path, PathBuf};
use std::process::Command;

pub const BLOOD_VERSION: &str = "0.0.19";
pub const PLATFORM_TOOLS_VERSION: &str = "v1.59";
/// The LLVM commit platform-tools v1.59 reports.
const CLANG_COMMIT: &str = "f8f60e993e4e92537132aca3af5af9cc761c78d9";

#[derive(Debug, Clone)]
pub struct Toolchain {
    pub blood: PathBuf,
    pub clang: PathBuf,
    pub lld: PathBuf,
    /// platform-tools' Rust, for the comparison programs only.
    pub rust: PathBuf,
}

/// `$BLOOD_SOLANA_HOME`, or `~/.cache/blood-solana`.
pub fn home() -> PathBuf {
    std::env::var_os("BLOOD_SOLANA_HOME").map(PathBuf::from).unwrap_or_else(|| {
        let user = std::env::var_os("HOME").map(PathBuf::from).unwrap_or_default();
        user.join(".cache/blood-solana")
    })
}

impl Toolchain {
    pub fn find() -> Result<Toolchain, String> {
        Self::at(&home())
    }

    pub fn at(home: &Path) -> Result<Toolchain, String> {
        let tools = home.join("platform-tools");
        let t = Toolchain {
            blood: home.join("blood/bin/blood"),
            clang: tools.join("llvm/bin/clang"),
            lld: tools.join("llvm/bin/ld.lld"),
            rust: tools.join("rust/bin"),
        };
        expect(&t.blood, &format!("blood {BLOOD_VERSION} "))?;
        expect(&t.clang, CLANG_COMMIT)?;
        Ok(t)
    }
}

fn expect(tool: &Path, wanted: &str) -> Result<(), String> {
    let hint = "run scripts/setup.sh";
    let out = Command::new(tool).arg("--version").output().map_err(|e| format!("cannot run {}: {e}; {hint}", tool.display()))?;
    let text = String::from_utf8_lossy(&out.stdout).into_owned();
    if text.contains(wanted) {
        return Ok(());
    }
    Err(format!("{} is not the pinned version (wanted {}, got {}); {hint}", tool.display(), wanted.trim(), text.lines().next().unwrap_or("nothing")))
}
