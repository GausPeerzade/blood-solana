#!/bin/sh
# Installs the two pinned compilers into $BLOOD_SOLANA_HOME (default ~/.cache/blood-solana) and checks
# their SHA-256 before unpacking. Nothing outside that folder changes. Rust for the host tools comes
# from rustup, by rust-toolchain.toml.
set -eu

BLOOD=0.0.19
TOOLS=v1.59
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)
    blood_file=blood-$BLOOD-linux-x86_64.tar.gz
    blood_sum=1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8
    tools_file=platform-tools-linux-x86_64.tar.bz2
    tools_sum=638ec41a63206a612885bfa8622c75f175f02a39d18f37e765b77b19f3bd7e0a
    ;;
  *)
    echo "setup: only Linux on x86-64 is pinned and tested so far, not $(uname -s) on $(uname -m)" >&2
    exit 1
    ;;
esac

mkdir -p "$home"
work=$(mktemp -d "$home/setup.XXXXXX")
trap 'rm -rf "$work"' EXIT

# fetch URL FILE SHA256
fetch() {
  echo "setup: downloading $2"
  curl --proto '=https' --fail --location --silent --show-error --retry 3 -o "$work/$2" "$1"
  echo "$3  $work/$2" | sha256sum --check --quiet
}

if [ ! -x "$home/blood/bin/blood" ]; then
  fetch "https://github.com/anomalyco/blood/releases/download/v$BLOOD/$blood_file" "$blood_file" "$blood_sum"
  version=$home/blood/toolchains/v$BLOOD
  mkdir -p "$version" "$home/blood/bin"
  # -p keeps the times of the precompiled standard library, which Blood compares with its sources.
  tar -xzpf "$work/$blood_file" -C "$version" --no-same-owner
  ln -sf "../toolchains/v$BLOOD/blood" "$home/blood/bin/blood"
fi

if [ ! -x "$home/platform-tools/llvm/bin/clang" ]; then
  fetch "https://github.com/anza-xyz/platform-tools/releases/download/$TOOLS/$tools_file" "$tools_file" "$tools_sum"
  mkdir "$work/platform-tools"
  tar -xjf "$work/$tools_file" -C "$work/platform-tools" --no-same-owner
  mv "$work/platform-tools" "$home/platform-tools"
fi

BLOOD_TOOLCHAIN=local "$home/blood/bin/blood" --version
"$home/platform-tools/llvm/bin/clang" --version | head -n 1
echo "setup: ready in $home"
