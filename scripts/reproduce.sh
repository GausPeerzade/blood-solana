#!/bin/sh
# usage: scripts/reproduce.sh [--update]
#
# Builds every Blood program and fails unless its bytes are the ones in programs/blood/SHA256SUMS. CI runs it on Linux, and the
# sums may have been written on a Mac, so it also says that the machine does not matter. --update writes the sums.
# There are three ways to build a program: with others at once, from nothing by itself (which `verify` does), and after an edit, with what
# is left of the build before. All have to give the same, and a program that did not change may not be built again.
# To compare one program with what a cluster holds, see `blood-solana verify PROGRAM --against FILE`.
set -eu

case "${1:-}" in "" | --update) ;; *) sed -n '2,9s/^# \{0,1\}//p' "$0" >&2; exit 2 ;; esac
cd "$(dirname "$0")/.."
sums=$PWD/programs/blood/SHA256SUMS
tool=${BLOOD_SOLANA:-$PWD/build/bin/blood-solana}
[ -x "$tool" ] || tool=$(command -v blood-solana || echo "${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}/bin/blood-solana")
[ -x "$tool" ] || { echo "reproduce: run scripts/install.sh first" >&2; exit 1; }

sum() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }

now=$(mktemp)
trap 'rm -f "$now"' EXIT
trap 'exit 1' INT TERM
rm -f build/.*.made-from
names=$("$tool" build | sed 's/: .*/.so/' | LC_ALL=C sort)
[ -n "$names" ] || { echo "reproduce: nothing was built" >&2; exit 1; }
# shellcheck disable=SC2086 # one name for each program, without spaces
(cd build && sum $names) >"$now"

if [ "${1:-}" = --update ]; then
  cp "$now" "$sums"
  echo "wrote programs/blood/SHA256SUMS"
elif diff "$sums" "$now"; then
  echo "$(wc -l <"$now" | tr -d ' ') programs have the committed bytes"
  for file in $names; do
    program=${file%.so}
    "$tool" verify "$program" --against "build/$file" >/dev/null
    rm "build/.$program.made-from"
    "$tool" build "$program" >/dev/null
  done
  (cd build && sum $names) | diff "$sums" -
  touch "$now"
  "$tool" build >/dev/null
  again=$(find build -maxdepth 1 -name '*.so' -newer "$now")
  [ -z "$again" ] || { echo "reproduce: built without need: $again" >&2; exit 1; }
  echo "each of them is the same when it is built alone and when it is built again"
else
  echo "reproduce: these programs are not the committed ones. If the change is meant, run scripts/reproduce.sh --update" >&2
  exit 1
fi
