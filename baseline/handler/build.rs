fn main() {
    let objects = concat!(env!("CARGO_MANIFEST_DIR"), "/../../build/baseline");
    for language in ["rust", "blood"] {
        if std::env::var_os(format!("CARGO_FEATURE_EXTERNAL_{}", language.to_uppercase())).is_some() {
            let object = format!("{objects}/scalar_{language}.o");
            println!("cargo:rerun-if-changed={object}");
            println!("cargo:rustc-link-arg={object}");
        }
    }
}
