//! `blood-solana init`: a workspace with the SDK inside it and one working program.
//!
//! The SDK is copied, not referenced: Blood 0.0.19 lets only a workspace's own packages open
//! `std.Unsafe`, which is how the SDK reaches the VM.

use std::path::Path;

macro_rules! sdk {
    ($($file:literal)*) => { &[$(($file, include_str!(concat!("../../../sdk/", $file)))),*] };
}

const SDK: &[(&str, &str)] = sdk! {
    "account.blood" "address.blood" "check.blood" "context.blood" "derive_check.blood" "derive_layout.blood"
    "error.blood" "invoke.blood" "layout.blood" "live.blood" "log.blood" "math.blood" "output.blood" "package.blood"
    "reader.blood" "scratch.blood" "sdk_tests.blood" "seeds.blood" "sys.blood" "system.blood" "sysvar.blood"
    "token.blood" "vm.blood"
};
const COUNTER: &str = include_str!("../../../programs/blood/counter/counter.blood");
const PACKAGE: &str = include_str!("../../../programs/blood/counter/package.blood");
const CASES: &str = include_str!("../../../programs/blood/counter/cases.toml");

/// Blood's keywords and scalar types, and the names a new workspace already uses.
const TAKEN: &[&str] = &[
    "all", "as", "assert", "bool", "break", "buf", "bundle", "catch", "const", "continue", "copy", "default",
    "defer", "dyn", "else", "ensures", "enum", "errdefer", "extern", "f16", "f32", "f64", "fail", "fails", "false",
    "fn", "for", "fork", "from", "i16", "i32", "i64", "i8", "if", "impl", "in", "is", "layer", "let", "linear",
    "loop", "match", "move", "mut", "namespace", "needs", "priv", "prop", "provide", "pub", "quote", "race",
    "race_ok", "recur", "region", "requires", "return", "scope", "sdk", "self", "service", "shareable", "simd",
    "solana", "std", "str", "struct", "test", "trait", "true", "try", "type", "u16", "u32", "u64", "u8", "view",
    "where", "while", "with_timeout",
];

pub fn init(args: &[String]) -> Result<(), String> {
    let [name] = args else { return Err("usage: blood-solana init NAME".into()) };
    create(Path::new("."), name)?;
    println!("created {name}/. Next:\n  cd {name}\n  blood-solana test");
    Ok(())
}

fn create(parent: &Path, name: &str) -> Result<(), String> {
    let valid = name.starts_with(|c: char| c.is_ascii_lowercase()) && name.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_');
    if !valid || TAKEN.contains(&name) {
        return Err(format!("`{name}` cannot name a program: use lowercase letters, digits and `_`, and no word that Blood or the SDK already uses"));
    }
    let top = parent.join(name);
    // Never writes into something that is already there.
    std::fs::create_dir(&top).map_err(|e| format!("{}: {e}", top.display()))?;
    let write = |path: String, text: &str| {
        let path = top.join(path);
        std::fs::create_dir_all(path.parent().unwrap()).and_then(|()| std::fs::write(&path, text)).map_err(|e| format!("{}: {e}", path.display()))
    };
    let version = sbpf_build::toolchain::BLOOD_VERSION;
    write("workspace.blood".into(), &format!("Workspace {{ members: [\"sdk\", \"programs/*\"], toolchain: \"{version}\" }}\n"))?;
    write(".gitignore".into(), ".blood/\nbuild/\n")?;
    for (file, text) in SDK {
        write(format!("sdk/{file}"), text)?;
    }
    let program = format!("programs/{name}");
    write(format!("{program}/package.blood"), &PACKAGE.replace("counter", name))?;
    let source = COUNTER
        .replace("/// The milestone program: an on-chain counter written entirely in Blood.", "/// An on-chain counter to start from.")
        .replace("namespace counter", &format!("namespace {name}"));
    write(format!("{program}/{name}.blood"), &source)?;
    let (_, cases) = CASES.split_once("\n\n").unwrap();
    write(format!("{program}/cases.toml"), &format!("# Each case is one instruction, the accounts it gets and what must be true afterwards.\n\n{cases}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn carries_the_whole_sdk() {
        let mut files: Vec<String> = std::fs::read_dir(concat!(env!("CARGO_MANIFEST_DIR"), "/../../sdk"))
            .unwrap()
            .map(|e| e.unwrap().file_name().into_string().unwrap())
            .filter(|f| f.ends_with(".blood"))
            .collect();
        files.sort();
        assert_eq!(files, SDK.iter().map(|(f, _)| *f).collect::<Vec<_>>());
    }

    #[test]
    fn creates_a_named_workspace_once() {
        let dir = std::env::temp_dir().join(format!("blood-solana-init-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        create(&dir, "tally").unwrap();
        let source = std::fs::read_to_string(dir.join("tally/programs/tally/tally.blood")).unwrap();
        assert!(source.contains("namespace tally"));
        assert!(std::fs::read_to_string(dir.join("tally/programs/tally/package.blood")).unwrap().contains("entry: \"tally.main\""));
        assert!(create(&dir, "tally").is_err());
        for bad in ["", "../x", "Tally", "1st", "a-b", "solana", "match", "u64"] {
            assert!(create(&dir, bad).is_err(), "{bad}");
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
