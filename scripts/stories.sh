#!/bin/sh
# usage: scripts/stories.sh [SEED [COUNT]]
#
# Runs new random uses of the escrow, the pool and the lending market: COUNT of each (default 20) from SEED on (default: a new
# one each time). Each is up to 54 instructions, and every one starts from what the one before it must have left. That comes from
# the specification in gen_cases.py, which also checks at each step that nothing is made, lost or taken from someone else.
# A seed always gives the same uses, so a failure can be repeated. Needs scripts/setup.sh and scripts/install.sh.
set -eu

seed=${1:-$(date +%s)}
count=${2:-20}
case "$seed$count" in *[!0-9]*) sed -n '2,7s/^# \{0,1\}//p' "$0" >&2; exit 2 ;; esac
cd "$(dirname "$0")/.."
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}
tool=$(pwd)/build/bin/blood-solana
[ -x "$tool" ] || tool=$(command -v blood-solana || echo "$home/bin/blood-solana")
[ -x "$tool" ] || { echo "stories: run scripts/install.sh first" >&2; exit 1; }

# A workspace of its own, so that the committed cases stay as they are.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM
mkdir -p "$work/new"
python3 -B programs/blood/gen_cases.py --stories "$seed" "$count" "$work/new"
mkdir "$work/programs" "$work/baseline"
cp -R sdk workspace.blood "$work/"
cp -R baseline/blood "$work/baseline/"
cp -R programs/blood "$work/programs/"
for name in escrow_app amm_app lending_app; do cp "$work/new/$name/cases.toml" "$work/programs/blood/$name/"; done
echo "stories: seeds $seed to $((seed + count - 1))"
cd "$work"
"$tool" test escrow_app amm_app lending_app
