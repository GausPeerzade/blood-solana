#!/bin/sh
# usage: scripts/reproduce.sh [--update]
#
# Builds every Blood program and fails unless its bytes are the ones in programs/blood/SHA256SUMS. CI runs it on Linux, and the
# sums may have been written on a Mac, so it also says that the machine does not matter. --update writes the sums.
# To compare one program with what a cluster holds, see `blood-solana verify PROGRAM --against FILE`.
set -eu

cd "$(dirname "$0")/.."
sums=$PWD/programs/blood/SHA256SUMS
tool=${BLOOD_SOLANA:-build/bin/blood-solana}

sum() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }

now=$(mktemp)
trap 'rm -f "$now"' EXIT
names=$("$tool" build | sed 's/: .*/.so/' | LC_ALL=C sort)
[ -n "$names" ] || { echo "reproduce: nothing was built" >&2; exit 1; }
# shellcheck disable=SC2086 # one name for each program, without spaces
(cd build && sum $names) >"$now"

if [ "${1:-}" = --update ]; then
  cp "$now" "$sums"
  echo "wrote programs/blood/SHA256SUMS"
elif diff "$sums" "$now"; then
  echo "$(wc -l <"$now" | tr -d ' ') programs have the committed bytes"
else
  echo "reproduce: these programs are not the committed ones. If the change is meant, run scripts/reproduce.sh --update" >&2
  exit 1
fi
