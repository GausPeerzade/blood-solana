#!/bin/sh
# usage: scripts/embed.sh
#
# Writes tools/cli/embedded.blood: the SDK and the starter program as text, which `blood-solana init` puts in a new
# workspace. Blood cannot read a file into a constant while it compiles, so this must run before the tool
# is built. scripts/install.sh does it. The file is not in git, because it would only repeat the SDK.
set -eu

cd "$(dirname "$0")/.."
out=tools/cli/embedded.blood
new=$(mktemp)
trap 'rm -f "$new"' EXIT
trap 'exit 1' INT TERM

# text NAME FILE: a constant that holds the file
text() {
  if grep -q '"####' "$2"; then echo "embed: $2 holds the end of a raw string" >&2; exit 1; fi
  printf 'const %s: str = r####"' "$1"
  cat "$2"
  printf '"####\n\n'
}

{
  printf '/// Written by `scripts/embed.sh`. Do not edit.\nnamespace blood_solana.embedded\n\n'
  text STARTER programs/blood/starter/starter.blood
  text PACKAGE programs/blood/starter/package.blood
  text CASES programs/blood/starter/cases.toml
  n=0
  for f in sdk/*.blood; do
    text "FILE_$n" "$f"
    n=$((n + 1))
  done
  printf '/// The files of the SDK: name and text.\npub const SDK: [(str, str); %s] = [\n' "$n"
  n=0
  for f in sdk/*.blood; do
    printf '    ("%s", FILE_%s),\n' "${f#sdk/}" "$n"
    n=$((n + 1))
  done
  printf ']\n'
} >"$new"
# An unchanged file keeps its time, so that nothing is built again.
cmp -s "$new" "$out" || cat "$new" >"$out"
