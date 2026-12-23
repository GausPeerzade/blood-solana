#!/bin/sh
# usage: scripts/install.sh [FOLDER]
#
# Builds `blood-solana` and its helper `blood-solana-vm` from this source, and puts both into FOLDER
# (default $BLOOD_SOLANA_HOME/bin, which is ~/.cache/blood-solana/bin). Run scripts/setup.sh first. The
# command is written in Blood. The helper is Rust, because it is Solana's own VM and loader. It needs
# rustup, and the version in rust-toolchain.toml.
set -eu

home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}
mkdir -p "${1:-$home/bin}"
to=$(cd "${1:-$home/bin}" && pwd)
cd "$(dirname "$0")/.."
[ -x "$home/blood/bin/blood" ] || { echo "install: run scripts/setup.sh first" >&2; exit 1; }

scripts/embed.sh
# Blood links with the clang on the path. The one that setup.sh installed can do it too.
if [ -z "${BLOOD_CC:-}" ] && ! command -v clang >/dev/null; then export BLOOD_CC="$home/platform-tools/llvm/bin/clang"; fi
new=$to/.blood-solana.$$
log=$(mktemp)
trap 'rm -f "$new" "$log"' EXIT
trap 'exit 1' INT TERM
export BLOOD_TOOLCHAIN=local
# The first run fetches the one package, at the commit and hash in tools/package.lock.
(cd tools && "$home/blood/bin/blood" pkg fetch && "$home/blood/bin/blood" build blood_solana.main --release -o "$new") >"$log" 2>&1 || { cat "$log" >&2; exit 1; }
cargo build --quiet --locked --release -p blood-solana-vm
# A program that is running can be replaced, but not written to.
mv "$new" "$to/blood-solana"
cp "${CARGO_TARGET_DIR:-target}/release/blood-solana-vm" "$new"
mv "$new" "$to/blood-solana-vm"
echo "install: blood-solana and blood-solana-vm are in $to"
case ":$PATH:" in *":$to:"*) ;; *) [ $# -gt 0 ] || echo "install: add it to your path: export PATH=\"$to:\$PATH\"" ;; esac
