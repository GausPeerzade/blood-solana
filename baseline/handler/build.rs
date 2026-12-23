fn main() {
    // Read when it runs: the benchmark builds copies of this package in folders that are gone afterwards,
    // and Cargo may run the script it compiled for an earlier one.
    println!("cargo:rerun-if-env-changed=CARGO_MANIFEST_DIR");
    let objects = format!("{}/../../build/baseline", std::env::var("CARGO_MANIFEST_DIR").unwrap());
    for language in ["rust", "blood"] {
        if std::env::var_os(format!("CARGO_FEATURE_EXTERNAL_{}", language.to_uppercase())).is_some() {
            let object = format!("{objects}/scalar_{language}.o");
            println!("cargo:rerun-if-changed={object}");
            println!("cargo:rustc-link-arg={object}");
        }
    }
}
