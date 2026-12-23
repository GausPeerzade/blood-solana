#!/bin/sh
# usage: scripts/devnet.sh [--clean]
#
# Tries the lending market on Solana's devnet with real prices: builds and deploys `lending_app`, then uses it from its first
# instruction to its last, with prices that Pyth signed a moment ago and that Pyth's own programs checked (clients/devnet/).
# It says what it does at each step, and fails if anything is not as expected.
#
#   --clean   closes the deployed program, which gives back most of the SOL. Nothing can be deployed to its address again
#
# Only devnet, where SOL and all tokens are worth nothing. It makes a key of its own, in ~/.cache/blood-solana/devnet, and never reads or
# changes your Solana configuration, keys or wallets. It needs:
#   - scripts/setup.sh --with-solana, and Node 22.18 or later
#   - about 0.7 devnet SOL. It asks devnet for some, and says what to do when devnet gives none
#   - an API key of Pyth's, in PYTH_API_KEY, or typed when it asks. It is sent only to https://pyth.dourolabs.app, the server of Douro Labs
#     that Pyth's documentation names, and not stored
# PYTH_PROGRAMS=compatible uses the other one of Pyth's two receiver programs.
set -eu

cd "$(dirname "$0")/.."
case "${1:-}" in "" | --clean) ;; *) sed -n '2,16s/^# \{0,1\}//p' "$0" >&2; exit 2 ;; esac
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}
bin=$home/solana/bin
# For a rehearsal: a validator on this machine that has Pyth's programs, and a server that answers like Pyth's.
cluster=${DEVNET_URL:-https://api.devnet.solana.com}
server=${PYTH_SERVER:-https://pyth.dourolabs.app/hermes}
case $cluster in
  https://api.devnet.solana.com) state=$home/devnet ;;
  http://127.0.0.1:*)
    # Only a port may follow: `http://127.0.0.1:x@host` is another host.
    case ${cluster#http://127.0.0.1:} in "" | *[!0-9]*) echo "devnet: DEVNET_URL can only be a validator on this machine" >&2; exit 2 ;; esac
    state=$home/rehearsal ;;
  *) echo "devnet: DEVNET_URL can only be a validator on this machine" >&2; exit 2 ;;
esac
stop() { echo "devnet: $1" >&2; exit 1; }

[ -x "$bin/solana" ] || stop "run scripts/setup.sh --with-solana first"
umask 077
mkdir -p "$state/home/.config/solana"
key=$state/home/.config/solana/id.json
program=$state/lending_app.json
# A home of its own for Solana's tools, so that they find neither your configuration nor your keys.
run() { HOME=$state/home BLOOD_SOLANA_HOME=$home "$@"; }
[ -f "$key" ] || run "$bin/solana-keygen" new --no-bip39-passphrase --silent --outfile "$key" >/dev/null
payer=$("$bin/solana-keygen" pubkey "$key")
# Fails when the cluster does not answer with a number.
lamports() { run "$bin/solana" balance --url "$cluster" --lamports "$payer" | sed 's/ .*//' | grep -x '[0-9][0-9]*'; }
# The key for Pyth, no longer in the environment of what this script starts.
api_key=${PYTH_API_KEY:-}
unset PYTH_API_KEY

if [ "${1:-}" = --clean ]; then
  lamports >/dev/null || stop "$cluster does not answer"
  if [ -f "$program" ]; then
    id=$("$bin/solana-keygen" pubkey "$program")
    if run "$bin/solana" program show --url "$cluster" "$id" >/dev/null 2>&1; then
      run "$bin/solana" program close "$id" --url "$cluster" --bypass-warning
      rm "$program"
    else
      echo "devnet: $id is not deployed, or $cluster did not answer"
    fi
  fi
  # What a deployment that broke off has left behind.
  run "$bin/solana" program close --buffers --url "$cluster" --bypass-warning || echo "devnet: could not look for buffers of a deployment that broke off" >&2
  echo "devnet: $payer has $(lamports) lamports, and its key is $key"
  exit 0
fi

command -v node >/dev/null || stop "install Node 22.18 or later first"
node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 22 || (a === 22 && b >= 18) ? 0 : 1)' || stop "Node 22.18 or later is needed, not $(node --version)"

if [ -z "$api_key" ]; then
  [ -t 0 ] || stop "set PYTH_API_KEY to a key from https://app.pyth.com"
  echo "Pyth gives prices only with an API key: sign up at https://app.pyth.com. There is a free trial."
  printf 'Paste the key (it will not show): '
  trap 'stty echo' EXIT
  trap 'exit 1' INT TERM
  stty -echo
  read -r api_key
  stty echo
  trap - EXIT INT TERM
  echo
  [ -n "$api_key" ] || stop "no key"
fi

# First, so that a wrong key costs nothing.
echo "1/5 asking Pyth for prices"
(cd clients && { [ node_modules/.package-lock.json -nt package-lock.json ] || npm ci --ignore-scripts --no-audit --no-fund; })
PYTH_SERVER=$server PYTH_API_KEY=$api_key node clients/devnet/check.ts

echo "2/5 building"
scripts/install.sh build/bin
build/bin/blood-solana build lending_app

# Whether devnet holds this very build already.
deployed=
if [ -f "$program" ]; then
  id=$("$bin/solana-keygen" pubkey "$program")
  if run "$bin/solana" program dump --url "$cluster" "$id" "$state/deployed.so" >/dev/null 2>&1 &&
    build/bin/blood-solana verify lending_app --against "$state/deployed.so" >/dev/null 2>&1; then deployed=1; fi
fi

echo "3/5 paying"
need=700000000
[ -z "$deployed" ] || need=150000000
has=$(lamports) || stop "$cluster does not answer"
if [ "$has" -lt $need ]; then
  run "$bin/solana" airdrop --url "$cluster" 1 "$payer" >/dev/null 2>&1 || true
  has=$(lamports) || stop "$cluster does not answer"
  if [ "$has" -lt $need ]; then
    echo "devnet: devnet gave no SOL. Send 1 devnet SOL to this address, for example from https://faucet.solana.com, and run this again:" >&2
    echo "  $payer" >&2
    exit 1
  fi
fi
echo "$payer has $has lamports"

echo "4/5 deploying"
if [ -n "$deployed" ]; then
  echo "lending_app: $id holds exactly this build already"
else
  [ -f "$program" ] || run "$bin/solana-keygen" new --no-bip39-passphrase --silent --outfile "$program" >/dev/null
  id=$("$bin/solana-keygen" pubkey "$program")
  run build/bin/blood-solana deploy lending_app --url "$cluster" --program-id "$program"
  sleep 2 # a program runs from the slot after its deployment
fi

echo "5/5 lending"
cd clients
npm run --silent generate
CLUSTER=$cluster PROGRAM=$id PAYER=$key PYTH_SERVER=$server PYTH_API_KEY=$api_key node devnet/lend.ts
echo "To get most of the SOL back: scripts/devnet.sh --clean"
