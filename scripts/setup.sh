#!/bin/sh
# usage: scripts/setup.sh [--with-solana] [--with-rust]
#
# Installs the two pinned compilers into $BLOOD_SOLANA_HOME (default ~/.cache/blood-solana) and checks
# their SHA-256 before unpacking. Nothing outside that folder changes. scripts/install.sh then builds the
# command and its helper. Of Solana's compiler release (platform-tools) that is LLVM's clang and lld, which are in the first
# quarter of the archive, so only that part is downloaded. --with-rust installs the whole release. Its Rust builds the programs that
# `blood-solana benchmark` and `compare` hold ours against, and nothing else needs it. --with-solana also installs Solana's command-line tools and test validator, which
# only `blood-solana deploy` and the scripts guide.sh, localnet.sh, clients.sh and devnet.sh need. Needs curl, tar and bzip2.
set -eu

BLOOD=0.0.19
TOOLS=v1.59
CLANG=f8f60e993e4e92537132aca3af5af9cc761c78d9 # the commit that its clang names
AGAVE=v4.3.2
with_solana= with_rust=
for option; do
  case "$option" in
    --with-solana) with_solana=1 ;;
    --with-rust) with_rust=1 ;;
    *) echo "usage: scripts/setup.sh [--with-solana] [--with-rust]" >&2; exit 2 ;;
  esac
done
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)
    blood_file=blood-$BLOOD-linux-x86_64.tar.gz
    blood_sum=1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8
    tools_file=platform-tools-linux-x86_64.tar.bz2
    tools_sum=638ec41a63206a612885bfa8622c75f175f02a39d18f37e765b77b19f3bd7e0a
    # The start of the same archive, up to the end of lld, and the two programs in it.
    start_size=111149056
    start_sum=fe94c969791e6f01e683f653a280846722f3db52ce063b690f0028c0f693f303
    clang_sum=12bd3eedd93554b3d65dfc35197dee0f47381525a128c5713ee0049bacd08689
    lld_sum=b72a4d3c74c35152f40a8525286fc5d072d1456630ca6a821e00654d2543803c
    solana_file=solana-release-x86_64-unknown-linux-gnu.tar.bz2
    solana_sum=5c9599d7fa397375df69d58e8d4f550ee45463dd6d1ecad9e5a1f053ce8e0933
    ;;
  Darwin-arm64)
    blood_file=blood-$BLOOD-macos-arm64.tar.gz
    blood_sum=7cbb55dae59d7224e2d1fb1c6a204a4d360105c258f7a8a0e463637ced922128
    tools_file=platform-tools-osx-aarch64.tar.bz2
    tools_sum=41a3910ad9409f4291816e53edf5a512e0791adc95cc38c21dc93df1f1934387
    start_size=114294784
    start_sum=1e47745676fc9e7420fd86ed2e7b561083b1890d1b8c641c21525660c7dddd79
    clang_sum=8ae18dbf345a8b09edbd4d08b90bcfc3273df8f747681c8de5320900779a0be3
    lld_sum=4765bb9ba798463f1e39808e8e7d8ff85807a214712dd4ecd3305e87a3817803
    solana_file=solana-release-aarch64-apple-darwin.tar.bz2
    solana_sum=5439bd2a42c9e8b39923377361a14c9267f6ce699308f9255fb71c3017af76fd
    ;;
  *)
    echo "setup: only Linux on x86-64 and macOS on arm64 are pinned so far, not $(uname -s) on $(uname -m)" >&2
    exit 1
    ;;
esac

mkdir -p "$home"
# What a killed run left here, if it is half a day old.
find "$home" -maxdepth 1 -name 'setup.*' -mmin +720 -exec rm -rf {} +
work=$(mktemp -d "$home/setup.XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM

# is FILE SHA256
is() {
  # macOS has shasum, and not always sha256sum.
  if command -v sha256sum >/dev/null; then sum=$(sha256sum "$work/$1"); else sum=$(shasum -a 256 "$work/$1"); fi
  if [ "${sum%% *}" != "$2" ]; then
    echo "setup: $1 has the wrong SHA-256: ${sum%% *}" >&2
    exit 1
  fi
}

# fetch URL FILE SHA256 [BYTES]: all of it, or only so many bytes from its start.
fetch() {
  echo "setup: downloading $2"
  curl --proto '=https' --fail --location --silent --show-error --retry 3 ${4:+--range "0-$(($4 - 1))"} -o "$work/$2" "$1"
  is "$2" "$3"
}

# What is there counts only if it runs and is the pinned version.
blood_works() { [ "$(BLOOD_TOOLCHAIN=local "$home/blood/bin/blood" --version 2>/dev/null | cut -d ' ' -f 1,2)" = "blood $BLOOD" ]; }
llvm_works() {
  "$home/platform-tools/llvm/bin/clang" --version 2>/dev/null | grep -q "$CLANG" && "$home/platform-tools/llvm/bin/ld.lld" --version >/dev/null 2>&1
}

if ! blood_works; then
  fetch "https://github.com/anomalyco/blood/releases/download/v$BLOOD/$blood_file" "$blood_file" "$blood_sum"
  version=$home/blood/toolchains/v$BLOOD
  rm -rf "$version"
  mkdir -p "$version" "$home/blood/bin"
  # -p keeps the times of the precompiled standard library, which Blood compares with its sources.
  tar -xzpf "$work/$blood_file" -C "$version" --no-same-owner
  ln -sf "../toolchains/v$BLOOD/blood" "$home/blood/bin/blood"
fi

platform_tools=https://github.com/anza-xyz/platform-tools/releases/download/$TOOLS/$tools_file
rustc=$home/platform-tools/rust/bin/rustc
[ ! -x "$rustc" ] || with_rust=1
if [ -n "$with_rust" ] && ! { [ -x "$rustc" ] && llvm_works; }; then
  fetch "$platform_tools" "$tools_file" "$tools_sum"
  mkdir "$work/platform-tools"
  tar -xjf "$work/$tools_file" -C "$work/platform-tools" --no-same-owner
elif ! llvm_works; then
  fetch "$platform_tools" "$tools_file" "$start_sum" "$start_size"
  mkdir "$work/platform-tools"
  # Both complain that the archive ends early, as it does. What came out is checked instead.
  bzip2 -dc "$work/$tools_file" 2>/dev/null |
    tar -xf - -C "$work/platform-tools" --no-same-owner ./llvm/bin/clang-22 ./llvm/bin/lld 2>/dev/null || true
  is platform-tools/llvm/bin/clang-22 "$clang_sum"
  is platform-tools/llvm/bin/lld "$lld_sum"
  ln -s clang-22 "$work/platform-tools/llvm/bin/clang"
  ln -s lld "$work/platform-tools/llvm/bin/ld.lld"
fi
if [ -d "$work/platform-tools" ]; then
  if [ -d "$home/platform-tools" ]; then mv "$home/platform-tools" "$work/older"; fi
  mv "$work/platform-tools" "$home/platform-tools"
fi

if [ -n "$with_solana" ]; then
  if [ ! -x "$home/solana/bin/solana" ]; then
    fetch "https://github.com/anza-xyz/agave/releases/download/$AGAVE/$solana_file" "$solana_file" "$solana_sum"
    tar -xjf "$work/$solana_file" -C "$work" --no-same-owner
    mv "$work/solana-release" "$home/solana"
  fi
  "$home/solana/bin/solana" --version
fi

BLOOD_TOOLCHAIN=local "$home/blood/bin/blood" --version
"$home/platform-tools/llvm/bin/clang" --version | head -n 1
blood_works && llvm_works || { echo "setup: a compiler in $home does not run, or is not the pinned one" >&2; exit 1; }
echo "setup: ready in $home. Next: scripts/install.sh"
