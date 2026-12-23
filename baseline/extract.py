#!/usr/bin/env python3
"""Compiles the scalar functions, one from Blood IR and one from Rust, to sBPF v0 objects.

Deliberately narrow: it copies the `counter_next` wrapper and the body it calls, and refuses
anything that refers to more than that.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("BLOOD_SOLANA_HOME", Path.home() / ".cache/blood-solana"))
TOOLS = HOME / "platform-tools"
OUT = HERE.parent / "build/baseline"
TARGET = "sbpf-solana-solana"


def functions(ir):
    """Every function body in a shard, by symbol."""
    found = {}
    for match in re.finditer(r"^define [^\n]*?@([\w$.]+)\([^\n]*\{\n.*?^\}", ir, re.M | re.S):
        found[match[1]] = match[0]
    return found


def main():
    ir_dir = OUT / "ir"
    shutil.rmtree(ir_dir, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [HOME / "blood/bin/blood", "build", "--release", "--emit", "ir", "--target", "linux-arm64", "-o", ir_dir, "scalar.main"],
        cwd=HERE.parent, check=True, stdout=subprocess.DEVNULL, env={**os.environ, "BLOOD_TOOLCHAIN": "local"},
    )
    bodies = {}
    for shard in sorted(ir_dir.glob("*.ll")):
        bodies.update(functions(shard.read_text()))
    wrapper = bodies["counter_next"]
    called = re.findall(r"@([\w$.]+)\(", wrapper.split("\n", 1)[1])
    if len(called) != 1 or "@" in bodies[called[0]].split("\n", 1)[1]:
        sys.exit("counter_next is no longer a scalar leaf; the narrow extraction does not apply")
    text = "\n".join([f'target triple = "{TARGET}"', bodies[called[0]], wrapper, "attributes #0 = { nounwind }", ""])
    source = OUT / "scalar_blood.ll"
    source.write_text(text)
    clang = TOOLS / "llvm/bin/clang"
    subprocess.run([clang, "-target", TARGET, "-O3", "-ffunction-sections", "-x", "ir", "-c", source, "-o", OUT / "scalar_blood.o"], check=True)
    subprocess.run(
        [TOOLS / "rust/bin/rustc", "--target", TARGET, "-O", "-Cpanic=abort", "--crate-type=lib", "--emit=obj",
         HERE / "rust/scalar.rs", "-o", OUT / "scalar_rust.o"],
        check=True,
    )


if __name__ == "__main__":
    main()
