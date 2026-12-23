# Third-party notices

Blood Solana is under the [MIT license](LICENSE). This page names what in this repository, or in what it builds, comes from others.

## Blood

- `patches/blood-0.0.19-sbpf-target.patch` changes the Blood compiler and quotes the lines around each change.
- Programs and tools that are built here contain the parts of Blood's standard library that they use. The tools also contain its `toml` package.
- `docs/research/` quotes short passages of its source.

Source: <https://github.com/anomalyco/blood>, version 0.0.19. Its other notices are in the `THIRD-PARTY-NOTICES.md` there.

```
MIT License

Copyright (c) 2026 Anomaly

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Downloaded, not contained

These are fetched when you build or test, at the versions that the scripts and lockfiles pin. Each has its own license.

| What | Used for |
|---|---|
| Blood's compiler, Anza's platform-tools (LLVM, Rust) and Solana's command-line tools | Building, deploying, a local validator |
| LiteSVM and Anza's crates (`Cargo.lock`) | `blood-solana-vm`, the test helper |
| Pinocchio, `solana-program`, Anchor and the crates they need | The programs that Blood is compared with |
| Codama, `@solana/kit` and the packages in `clients/package-lock.json` | Generating and testing TypeScript clients |
| Z3 | `scripts/prove.py` |

## Test data

`clients/test/update.b64` was made here with Pyth's Rust library `pythnet-sdk` and its public test guardians. It is no real price.
`programs/blood/lending_app/cases.toml` has two accounts in the bytes that `pyth-solana-receiver-sdk` 2.0.0 writes.

## Names

Blood, Solana, Anza, Pinocchio, Anchor, Pyth and Wormhole are names of their owners. They are used here to say what is meant, and none of them
endorses this project.
