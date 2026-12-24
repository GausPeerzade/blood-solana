#!/bin/sh
# usage: scripts/rebuilds.sh
#
# Tries to get a wrong or a stale program out of the quick ways to build one, in a new project whose path has a space: a store that is damaged, or
# taken by another build; a build that was killed; sources that change while they are read; packages that a program uses without
# saying so; programs that only fit together. Each time `verify`, which builds from nothing, has to agree. Needs scripts/install.sh.
set -eu

cd "$(dirname "$0")/.."
tool=${BLOOD_SOLANA:-$PWD/build/bin/blood-solana}
[ -x "$tool" ] || { echo "rebuilds: run scripts/install.sh build/bin first" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM
fail() { echo "rebuilds: $*" >&2; exit 1; }

mkdir "$work/a space"
cd "$work/a space"
"$tool" init w >/dev/null
cd w
rm -r programs/w

# program NAME CODE [SYMBOL]: one that returns what `run` does.
program() {
  mkdir -p "programs/$1"
  symbols='"entrypoint"'
  [ -z "${3:-}" ] || symbols="$symbols, \"$3\""
  cat >"programs/$1/package.blood" <<X
Package { name: "$1", src: ".", entry: "$1.main", caps: [], deps: [Dep { name: "solana", allow_ffi: true }], ffi: Ffi { symbols: [$symbols] } }
X
  cat >"programs/$1/$1.blood" <<X
namespace $1

$2

@export("entrypoint")
pub fn entrypoint(input: u64, ix: u64) -> u64 { provide { ${4:-}std.Unsafe } { run(ix) } }

pub fn main() -> u8 { entrypoint(0, 0).to_u8() }
X
}
change() { sed "s/$2/$3/" "$1" >"$work/changed" && cat "$work/changed" >"$1"; }
same() {
  for name; do
    "$tool" build "$name" >/dev/null || fail "$name was not built: $what"
    "$tool" verify "$name" --against "build/$name.so" >/dev/null || fail "$name is stale or wrong: $what"
  done
  echo "ok    $what"
}

program a 'fn run(ix: u64) -> u64 { 11 }'
program b 'fn run(ix: u64) -> u64 { 22 }'

what="four builds at once, in a new store"
for name in a b a b; do "$tool" build $name >/dev/null 2>"$work/$name.log" & done
wait
[ ! -s "$work/a.log" ] && [ ! -s "$work/b.log" ] || { cat "$work/a.log" "$work/b.log"; fail "$what"; }
same a b

what="four tests at once, in a new store"
rm -rf build
for n in 1 2 3 4; do "$tool" test >"$work/$n.log" 2>&1 || echo "$what" >>"$work/failed" & done
wait
[ ! -e "$work/failed" ] || { cat "$work"/?.log; fail "$what"; }
same a b

what="after a build that was killed"
rm -rf build
"$tool" build a >/dev/null 2>&1 &
sleep 0.4
kill -9 $! 2>/dev/null || true
wait $! 2>/dev/null || true
same a

what="with a damaged store"
# Removed first, because Blood links some of them to its own copies elsewhere.
find build/.blood -type f -size +0c | while read -r file; do rm "$file" && : >"$file"; done
change programs/a/a.blood 11 12
"$tool" test >/dev/null 2>&1 || { "$tool" test; fail "$what: test"; }
same a

what="with a file in the place of the store"
rm -rf build/.blood
echo x >build/.blood
change programs/a/a.blood 12 13
same a

for pause in 0.05 0.3 0.8; do
  what="after a change that was taken back during a build, $pause s after its start"
  echo "// $pause" >>programs/a/a.blood
  "$tool" build a >/dev/null 2>&1 &
  sleep $pause
  change programs/a/a.blood 13 33333
  sleep 0.1
  change programs/a/a.blood 33333 13
  wait
  same a
done

what="next to a program that is wrong, with a change that is taken back"
program b 'fn run(ix: u64) -> u64 { true }'
if "$tool" build b >/dev/null 2>&1; then fail "a wrong program was built"; fi
"$tool" build a b >/dev/null 2>&1 &
sleep 0.3
change programs/a/a.blood 13 33333
wait
change programs/a/a.blood 33333 13
same a

what="after a change in a package that the program does not name"
mkdir -p libs/zed
echo 'Package { name:"zed", src: "." }' >libs/zed/package.blood
printf 'namespace zed\n\npub fn value() -> u64 { 11 }\n' >libs/zed/zed.blood
change workspace.blood 'members: \[' 'members: ["libs\/*", '
program a 'fn run(ix: u64) -> u64 { zed.value() }'
"$tool" build a >/dev/null
change libs/zed/zed.blood 11 4711
same a

what="programs that only work together are refused"
program a 'extern service E { fn helper(x: u64) -> u64 = "helper_sym"; }
fn run(ix: u64) -> u64 needs { E, std.Unsafe } { E.helper(ix) }' helper_sym "E, "
program b '@export("helper_sym")
pub fn helper(x: u64) -> u64 { x * 3 }
fn run(ix: u64) -> u64 { ix }' helper_sym
change programs/b/b.blood '{ run(ix) }' '{ run(ix) ^ helper(ix) }'
if "$tool" build >"$work/log" 2>&1 || ! grep -q "undefined symbol: helper_sym" "$work/log"; then cat "$work/log"; fail "$what"; fi
echo "ok    $what"

what="programs without the usual main are refused, next to others too"
program a 'fn run(ix: u64) -> u64 { 11 }'
for other in 'pub fn main() -> u8 { 0 }' ''; do
  program b 'fn run(ix: u64) -> u64 { 22 }'
  change programs/b/b.blood 'pub fn main.*' "$other"
  if "$tool" build >/dev/null 2>&1 || "$tool" build b >/dev/null 2>&1; then fail "$what"; fi
done
echo "ok    $what"
