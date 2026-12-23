mod bench;
mod commands;
mod init;
mod loader;
mod scenario;
mod trace;

const USAGE: &str = "\
blood-solana: Solana programs written in Blood

  blood-solana init NAME                 start a project in ./NAME
  blood-solana build [PROGRAM]...        compile programs to build/PROGRAM.so
  blood-solana test [PROGRAM]...         run Blood tests, then the cases in PROGRAM/cases.toml
  blood-solana benchmark [GROUP]...      measure every implementation in bench/suite.toml
  blood-solana benchmark --check         fail if a Blood program's cost or size is not the published one
  blood-solana verify PROGRAM [--against FILE]
                                         rebuild twice, compare bytes and check the image
  blood-solana deploy PROGRAM --url URL [--program-id KEYPAIR]
                                         deploy with the Solana CLI (never to mainnet) and read it back

Options for build and test: --null-checks keeps the null check on raw pointers.
";

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let Some((verb, rest)) = args.split_first() else {
        eprint!("{USAGE}");
        return 2.into();
    };
    let result = match verb.as_str() {
        "init" => init::init(rest),
        "build" => commands::build(rest),
        "test" => commands::test(rest),
        "benchmark" => bench::benchmark(rest),
        "verify" => commands::verify(rest),
        "deploy" => commands::deploy(rest),
        "--help" | "-h" | "help" => {
            print!("{USAGE}");
            Ok(())
        }
        other => Err(format!("unknown command `{other}`\n\n{USAGE}")),
    };
    match result {
        Ok(()) => 0.into(),
        Err(e) => {
            eprintln!("error: {e}");
            1.into()
        }
    }
}
