#!/bin/sh
# usage: scripts/clients.sh [tool | idl | check | all]
#
#   tool    builds the IDL command, build/idl, and installs what the generator of clients needs
#   idl     writes the applications' interfaces again, into clients/idl/
#   check   tests the command, and fails if one of them is not what its program says today. Then it generates
#           the TypeScript clients, compiles them, and tests them without a validator
#   all     check, then uses every instruction through its client on a private validator (the default)
#
# The validator listens on 127.0.0.1, on ports that were free, uses keys made for this run, and is stopped
# and deleted at the end. Needs Node 22.18 or later, and for `all` what `scripts/setup.sh --with-solana` installs.
set -eu

cd "$(dirname "$0")/.."
root=$(pwd)
what=${1:-all}
case $what in tool | idl | check | all) ;; *) sed -n '2,11s/^# \{0,1\}//p' "$0" >&2; exit 2 ;; esac
programs="amm_app escrow_app lending_app"
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}
export NO_PROXY=127.0.0.1 no_proxy=127.0.0.1

work=$(mktemp -d)
validator=
trap '[ -z "$validator" ] || { kill "$validator" 2>/dev/null; wait "$validator" 2>/dev/null; } || true; rm -rf "$work"' EXIT
trap 'exit 1' INT TERM

# In a workspace of its own, because the others in tools/ need packages and generated files that this one does not.
rm -rf build/idl-tool/idl
mkdir -p build/idl-tool
cp -R tools/idl build/idl-tool/
echo 'Workspace { members: ["idl"] }' >build/idl-tool/workspace.blood
quiet() { "$@" >"$work/log" 2>&1 || { cat "$work/log" >&2; exit 1; }; }
blood() { (cd build/idl-tool && BLOOD_TOOLCHAIN=local "$home/blood/bin/blood" "$@"); }
quiet blood build idl.main -o "$root/build/idl"
modules() { [ node_modules/.package-lock.json -nt package-lock.json ] || npm ci --ignore-scripts --no-audit --no-fund; }
if [ "$what" = tool ]; then
  cd clients
  modules
  exit 0
fi

for name in $programs; do (cd "programs/blood/$name" && "$root/build/idl" "$name" --out "$work/$name.json"); done
if [ "$what" = idl ]; then
  for name in $programs; do cp "$work/$name.json" clients/idl/; done
  exit 0
fi
quiet blood test idl
for name in $programs; do
  diff -u "clients/idl/$name.json" "$work/$name.json" || { echo "clients: clients/idl/$name.json is out of date: run scripts/clients.sh idl" >&2; exit 1; }
done

cd clients
modules
npm run --silent check
[ "$what" = all ] || exit 0
cd "$root"

bin=$home/solana/bin
[ -x "$bin/solana-test-validator" ] || { echo "clients: run scripts/setup.sh --with-solana first" >&2; exit 1; }
scripts/install.sh build/bin

# Four free ports in a row: for requests, for subscriptions, which the validator puts next to it, for the faucet, and
# for gossip, whose usual port another validator on this machine would have.
port=$(node -e '
const { createServer } = require("node:net");
const free = (p) => new Promise((done) => { const s = createServer().once("error", () => done(false)).listen(p, "127.0.0.1", () => s.close(() => done(true))); });
(async () => {
  for (let p = 20100 + Math.floor(Math.random() * 5000); ; p++) if ((await Promise.all([0, 1, 2, 3].map((n) => free(p + n)))).every(Boolean)) return console.log(p);
})();')
url=http://127.0.0.1:$port

# The features that are active on mainnet, by the list LiteSVM carries.
features=
for f in $(build/bin/blood-solana-vm --inactive-features); do features="$features --deactivate-feature $f"; done

# A home of its own, so that the user's Solana configuration and keys are neither read nor changed.
key=$work/home/.config/solana/id.json
run() { HOME=$work/home BLOOD_SOLANA_HOME=$home "$@"; }
run "$bin/solana-keygen" new --no-bip39-passphrase --silent --outfile "$key" >/dev/null
# shellcheck disable=SC2086 # one word for each feature
HOME=$work/home "$bin/solana-test-validator" --ledger "$work/ledger" --mint "$("$bin/solana-keygen" pubkey "$key")" \
  --bind-address 127.0.0.1 --rpc-port "$port" --faucet-port $((port + 2)) --gossip-port $((port + 3)) --quiet $features \
  >"$work/validator.log" 2>&1 &
validator=$!
tries=0
until run "$bin/solana" --url "$url" block-height 2>/dev/null | grep -q '[1-9]'; do
  tries=$((tries + 1))
  if [ $tries -gt 60 ] || ! kill -0 "$validator" 2>/dev/null; then
    echo "clients: the validator did not start" >&2
    tail -n 20 "$work/validator.log" "$work/ledger/validator.log" >&2 || true
    exit 1
  fi
  sleep 1
done

addresses=
for name in $programs; do
  "$bin/solana-keygen" new --no-bip39-passphrase --silent --outfile "$work/$name.key.json" >/dev/null
  run build/bin/blood-solana deploy "$name" --url "$url" --program-id "$work/$name.key.json" | grep deployed
  addresses="$addresses $name=$("$bin/solana-keygen" pubkey "$work/$name.key.json")"
done
sleep 1 # a program runs from the slot after its deployment

cd clients
VALIDATOR=$url PROGRAMS=${addresses# } node --test --test-reporter=spec test/e2e.test.ts
