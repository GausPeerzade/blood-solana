#!/bin/sh
# usage: scripts/localnet.sh [--all-features]
#
# Deploys the example programs to a fresh validator on this machine, calls them, upgrades one, and
# compares results and compute units with bench/results/results.json. The validator has the features
# that are active on mainnet, by the list LiteSVM carries, or every feature with --all-features. It
# uses keys made for this run, and is stopped and deleted at the end. Solana's test validator answers on its ports from outside this machine
# too, whatever its --bind-address says, so mind your firewall.
set -eu

case "${1:-}" in "" | --all-features) ;; *) sed -n '2,10s/^# \{0,1\}//p' "$0" >&2; exit 2 ;; esac
cd "$(dirname "$0")/.."
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}
bin=$home/solana/bin
[ -x "$bin/solana-test-validator" ] || { echo "localnet: run scripts/setup.sh --with-solana first" >&2; exit 1; }
port=18899
url=http://127.0.0.1:$port
export NO_PROXY=127.0.0.1 no_proxy=127.0.0.1

scripts/install.sh build/bin
(cd tools && BLOOD_TOOLCHAIN=local "$home/blood/bin/blood" build localnet.main -o ../build/bin/localnet) >build/bin/localnet.log 2>&1 || { cat build/bin/localnet.log >&2; exit 1; }
work=$(mktemp -d)
validator=
trap '[ -z "$validator" ] || { kill "$validator" 2>/dev/null; wait "$validator" 2>/dev/null; } || true; rm -rf "$work"' EXIT
trap 'exit 1' INT TERM

features=
if [ "${1:-}" != --all-features ]; then
  for f in $(build/bin/blood-solana-vm --inactive-features); do features="$features --deactivate-feature $f"; done
fi

# A home of its own, so that the user's Solana configuration and keys are neither read nor changed.
key=$work/home/.config/solana/id.json
"$bin/solana-keygen" new --no-bip39-passphrase --silent --outfile "$key" >/dev/null
# shellcheck disable=SC2086 # one word for each feature
HOME=$work/home "$bin/solana-test-validator" --ledger "$work/ledger" --mint "$("$bin/solana-keygen" pubkey "$key")" \
  --bind-address 127.0.0.1 --rpc-port $port --faucet-port 19900 --quiet $features >"$work/validator.log" 2>&1 &
validator=$!

run() { HOME=$work/home BLOOD_SOLANA_HOME=$home "$@"; }
tries=0
until run "$bin/solana" --url $url block-height 2>/dev/null | grep -q '[1-9]'; do
  tries=$((tries + 1))
  if [ $tries -gt 60 ] || ! kill -0 "$validator" 2>/dev/null; then
    echo "localnet: the validator did not start. Is another one running?" >&2
    tail -n 20 "$work/validator.log" >&2
    exit 1
  fi
  sleep 1
done

addresses=
for name in noop counter arithmetic accounts pda cpi token vault escrow amm lending escrow_app amm_app lending_app; do
  "$bin/solana-keygen" new --no-bip39-passphrase --silent --outfile "$work/$name.json" >/dev/null
  run build/bin/blood-solana deploy $name --url $url --program-id "$work/$name.json" | grep deployed
  addresses="$addresses $name=$("$bin/solana-keygen" pubkey "$work/$name.json")"
done
# Deploying to the same address again is an upgrade.
run build/bin/blood-solana deploy counter --url $url --program-id "$work/counter.json" | grep deployed

sleep 1 # an upgraded program runs from the next slot
# shellcheck disable=SC2086 # NAME=ADDRESS words
build/bin/localnet $port bench/results/results.json "$key" $addresses
