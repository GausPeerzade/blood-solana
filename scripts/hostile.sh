#!/bin/sh
# usage: scripts/hostile.sh [SEED [RUNS]]
#
# Looks for hostile accounts that the escrow, the pool or the lending market would accept, with scripts/hostile/run.py: every account of a
# prepared world in every place of every honest instruction, then up to RUNS random instructions for each program (default 20000) from SEED (default:
# a new one each time). Whatever succeeds must take nothing from someone who did not sign, and must leave the books right.
set -eu

seed=${1:-$(date +%s)}
runs=${2:-20000}
case "$seed$runs" in *[!0-9]*) sed -n '2,6s/^# \{0,1\}//p' "$0" >&2; exit 2 ;; esac
cd "$(dirname "$0")/.."
tool=$PWD/build/bin/blood-solana
[ -x "$tool" ] || tool=$(command -v blood-solana || echo "${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}/bin/blood-solana")
[ -x "$tool" ] || { echo "hostile: run scripts/install.sh first" >&2; exit 1; }
"$tool" build escrow_app amm_app lending_app >/dev/null
echo "hostile: seed $seed"
for program in escrow_app amm_app lending_app; do
  python3 -B scripts/hostile/run.py $program --singles
  python3 -B scripts/hostile/run.py $program --runs "$runs" --seed "$seed"
done
