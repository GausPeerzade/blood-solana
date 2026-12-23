# Security

**This project is pre-alpha and was not audited.** Nothing here was ever deployed to a public network. Do not use it with real funds.

## Report a problem

Please report it in private, with GitHub's form: [Security, Report a vulnerability](https://github.com/GausPeerzade/blood-solana/security/advisories/new). Do not open
a public issue. Say what goes wrong and how to repeat it. A case for `cases.toml` that shows it is the best report there is.

There is no reward, and no promise of how soon you get an answer. Fixes go to `main`: no older version is maintained.

## What counts

- A program built with the SDK that reads or writes outside what it checked, or accepts an account that its declaration excludes
- The build pipeline making a program that does something else than its source, or a check of the image that can be passed wrongly
- `escrow_app`, `amm_app` or `lending_app`: taking or locking tokens of others in a way that the header of the program does not name
- `blood-solana deploy` reaching a network that it should refuse, or a script that uses keys or files it says it does not

Known limits are not reports, but better ideas for them are welcome: they are in
[docs/architecture.md](docs/architecture.md#known-limits), in the header of each application and in
[what the SDK does not do for you](docs/architecture.md#what-the-sdk-does-not-do-for-you).

A fault in Blood itself, Solana's tools, LiteSVM or Pyth belongs to those projects. Tell us too if it makes a program here unsafe.
