#!/bin/sh
# usage: scripts/install.sh [FOLDER]
#
# Builds `blood-solana` and its helper `blood-solana-vm` from this source, and puts both into FOLDER
# (default $BLOOD_SOLANA_HOME/bin, which is ~/.cache/blood-solana/bin). Run scripts/setup.sh first. The
# command is written in Blood. The helper is Rust, because it is Solana's own VM and loader. It needs
# rustup, and the version in rust-toolchain.toml. What cargo leaves behind is removed again, unless there is a
# folder for it already: `target`, or $CARGO_TARGET_DIR.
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
work=
trap 'rm -rf "$new" "$log" "$work"' EXIT
trap 'exit 1' INT TERM
export BLOOD_TOOLCHAIN=local
# The first run fetches the one package, at the commit and hash in tools/package.lock.
(cd tools && "$home/blood/bin/blood" pkg fetch && "$home/blood/bin/blood" build blood_solana.main --release -o "$new") >"$log" 2>&1 || { cat "$log" >&2; exit 1; }
# A program that is running can be replaced, but not written to.
mv "$new" "$to/blood-solana"

# The helper takes a minute or two, so it is built only if none was made from this source yet.
source=$(cat Cargo.toml Cargo.lock rust-toolchain.toml crates/vm/Cargo.toml crates/vm/src/*.rs | cksum)
current() { [ -x "$1/blood-solana-vm" ] && [ "$source" = "$(cat "$1/.blood-solana-vm.source" 2>/dev/null)" ]; }
keep=${CARGO_TARGET_DIR:-}
[ -n "$keep" ] || [ ! -d target ] || keep=target
helper=
if [ -z "$keep" ] && current "$to"; then
  :
elif [ -z "$keep" ] && current "$home/bin"; then
  helper=$home/bin/blood-solana-vm
else
  [ -n "$keep" ] || { work=$(mktemp -d "$home/target.XXXXXX"); keep=$work; }
  CARGO_TARGET_DIR=$keep cargo build --quiet --locked --release -p blood-solana-vm
  helper=$keep/release/blood-solana-vm
fi
if [ -n "$helper" ]; then
  cp "$helper" "$new"
  mv "$new" "$to/blood-solana-vm"
  echo "$source" >"$to/.blood-solana-vm.source"
fi
echo "install: blood-solana and blood-solana-vm are in $to"
case ":$PATH:" in *":$to:"*) ;; *) [ $# -gt 0 ] || echo "install: add it to your path: export PATH=\"$to:\$PATH\"" ;; esac
