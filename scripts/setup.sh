#!/bin/sh
# usage: scripts/setup.sh [--with-solana]
#
# Installs the two pinned compilers into $BLOOD_SOLANA_HOME (default ~/.cache/blood-solana) and checks
# their SHA-256 before unpacking. Nothing outside that folder changes. scripts/install.sh then builds the
# command and its helper. --with-solana also installs Solana's command-line tools and test validator, which
# only `blood-solana deploy` and the scripts guide.sh, localnet.sh, clients.sh and devnet.sh need. Needs curl, tar and bzip2.
set -eu

BLOOD=0.0.19
TOOLS=v1.59
AGAVE=v4.3.2
case "${1:-}" in
  "") with_solana= ;;
  --with-solana) with_solana=1 ;;
  *) echo "usage: scripts/setup.sh [--with-solana]" >&2; exit 2 ;;
esac
home=${BLOOD_SOLANA_HOME:-$HOME/.cache/blood-solana}

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)
    blood_file=blood-$BLOOD-linux-x86_64.tar.gz
    blood_sum=1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8
    tools_file=platform-tools-linux-x86_64.tar.bz2
    tools_sum=638ec41a63206a612885bfa8622c75f175f02a39d18f37e765b77b19f3bd7e0a
    solana_file=solana-release-x86_64-unknown-linux-gnu.tar.bz2
    solana_sum=5c9599d7fa397375df69d58e8d4f550ee45463dd6d1ecad9e5a1f053ce8e0933
    ;;
  Darwin-arm64)
    blood_file=blood-$BLOOD-macos-arm64.tar.gz
    blood_sum=7cbb55dae59d7224e2d1fb1c6a204a4d360105c258f7a8a0e463637ced922128
    tools_file=platform-tools-osx-aarch64.tar.bz2
    tools_sum=41a3910ad9409f4291816e53edf5a512e0791adc95cc38c21dc93df1f1934387
    solana_file=solana-release-aarch64-apple-darwin.tar.bz2
    solana_sum=5439bd2a42c9e8b39923377361a14c9267f6ce699308f9255fb71c3017af76fd
    ;;
  *)
    echo "setup: only Linux on x86-64 and macOS on arm64 are pinned so far, not $(uname -s) on $(uname -m)" >&2
    exit 1
    ;;
esac

mkdir -p "$home"
work=$(mktemp -d "$home/setup.XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM

# fetch URL FILE SHA256
fetch() {
  echo "setup: downloading $2"
  curl --proto '=https' --fail --location --silent --show-error --retry 3 -o "$work/$2" "$1"
  # macOS has shasum, and not always sha256sum.
  if command -v sha256sum >/dev/null; then sum=$(sha256sum "$work/$2"); else sum=$(shasum -a 256 "$work/$2"); fi
  if [ "${sum%% *}" != "$3" ]; then
    echo "setup: $2 has the wrong SHA-256: ${sum%% *}" >&2
    exit 1
  fi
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
echo "setup: ready in $home. Next: scripts/install.sh"
