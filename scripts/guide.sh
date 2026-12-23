#!/bin/sh
# usage: scripts/guide.sh [check | all]
#
#   check   that the code in docs/guide.md is that of programs/blood/starter, that `init` makes a project whose tests pass, and that
#           a client can be made for it
#   all     check, then deploys the project to a validator on this machine and runs the guide's count.ts (the default)
#
# Needs scripts/install.sh, Node 22.18 or later, and for `all` what `scripts/setup.sh --with-solana` installs. The validator uses
# Solana's usual ports, as in the guide, so no other may be running. It is stopped and deleted at the end.
set -eu

cd "$(dirname "$0")/.."
root=$(pwd)
what=${1:-all}
case $what in check | all) ;; *) sed -n '2,10s/^# \{0,1\}//p' "$0" >&2; exit 2 ;; esac
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}
bin=$home/solana/bin
export NO_PROXY=127.0.0.1 no_proxy=127.0.0.1

work=$(mktemp -d)
validator=
trap '[ -z "$validator" ] || { kill "$validator" 2>/dev/null; wait "$validator" 2>/dev/null; } || true; rm -rf "$work"' EXIT
trap 'exit 1' INT TERM

# The blocks of code, but for comments, are pieces of the starter program. What is TypeScript goes to count.ts.
python3 - "$work/count.ts" <<'PY'
import re, sys
from pathlib import Path
blocks = re.findall(r"```(\w+)\n(.*?)```", Path("docs/guide.md").read_text(), re.S)
plain = lambda text: "\n".join(x for x in text.splitlines() if not x.strip().startswith("///"))
for kind, file in (("blood", "starter.blood"), ("toml", "cases.toml")):
    whole = plain((Path("programs/blood/starter") / file).read_text())
    found = [b for k, b in blocks if k == kind]
    assert found
    for b in found:
        if plain(b).strip() not in whole:
            sys.exit(f"guide: this is not in programs/blood/starter/{file}:\n{b}")
[code] = [b for k, b in blocks if k == "ts"]
Path(sys.argv[1]).write_text(code)
PY

scripts/clients.sh tool
PATH=$root/build/bin:$PATH
cd "$work"
blood-solana init tally
cd tally
blood-solana test
mv ../count.ts .
ln -s "$root/clients/node_modules" node_modules
npm init -y >/dev/null
npm pkg set type=module
client() { blood-solana idl tally "$@" --out tally.json && node "$root/clients/generate.ts" tally.json clients; }
if [ "$what" = check ]; then
  client
  echo "guide: the program, its tests and its client are as the guide says"
  exit 0
fi

[ -x "$bin/solana-test-validator" ] || { echo "guide: run scripts/setup.sh --with-solana first" >&2; exit 1; }
# A home of its own, so that the user's Solana configuration and keys are neither read nor changed.
run() { HOME=$work/home BLOOD_SOLANA_HOME=$home "$@"; }
mkdir "$work/home"
run "$bin/solana-keygen" new --no-bip39-passphrase --silent
HOME=$work/home "$bin/solana-test-validator" --quiet --ledger "$work/ledger" >"$work/validator.log" 2>&1 &
validator=$!
tries=0
until run "$bin/solana" --url localhost block-height 2>/dev/null | grep -q '[1-9]'; do
  tries=$((tries + 1))
  if [ $tries -gt 60 ] || ! kill -0 "$validator" 2>/dev/null; then
    echo "guide: the validator did not start. Is another one running?" >&2
    tail -n 20 "$work/validator.log" >&2
    exit 1
  fi
  sleep 1
done
address=$(run blood-solana deploy tally --url localhost | sed -n 's/.*deployed as \([^,]*\),.*/\1/p')
client --address "$address"
said=$(node count.ts)
[ "$said" = "count: 5n" ] || { echo "guide: count.ts said: $said" >&2; exit 1; }
echo "guide: every step works"
