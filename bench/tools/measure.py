#!/usr/bin/env python3
"""usage: bench/tools/measure.py BLOOD_SOLANA_BINARY

Runs one version of the command-line tool through the same jobs and prints what each cost: the median
wall time of the runs, the CPU time and the peak memory of the largest process. Run it on an idle
machine, once per binary, from the repository.

Most of a build is Blood, clang and the linker, which no tool can change. So each job also runs with
those replaced by a small program that hands back recorded files (replay.c): what is left is the tool
itself, its helper, and the cost of starting that many processes. Needs Linux and clang."""
import json, os, shutil, statistics, subprocess, sys, tempfile

def once(argv, env):
    done = subprocess.run([replay, "--time", *argv], env=env, stdout=subprocess.PIPE, text=True)
    if done.returncode != 0:
        sys.exit(f"{argv} failed")
    wall, cpu, kilobytes = done.stdout.split()
    return float(wall), float(cpu), int(kilobytes) / 1024

def measure(jobs, env, what):
    rows = {}
    for name, (args, runs) in jobs.items():
        once([tool, *args], env)
        got = [once([tool, *args], env) for _ in range(runs)]
        wall, cpu, memory = (statistics.median(x) for x in zip(*got))
        rows[name] = {"wall_ms": round(wall, 2), "cpu_ms": round(cpu, 2), "peak_mb": round(memory, 1), "runs": runs}
        print(f"{what:<8} {name:<16} {wall:>9.2f} ms  {cpu:>9.2f} ms cpu  {memory:>7.1f} MB peak", file=sys.stderr)
    return rows

def record(folder, programs):
    """Real builds with this tool, whose files are kept, and stand-ins for the compilers beside them."""
    home = os.environ.get("BLOOD_SOLANA_HOME") or os.path.expanduser("~/.cache/blood-solana")
    clang = "platform-tools/llvm/bin/clang"
    for name, path in (("blood", "blood/bin/blood"), ("clang", clang)):
        with open(f"{folder}/{name}.version", "wb") as f:
            f.write(subprocess.run([f"{home}/{path}", "--version"], stdout=subprocess.PIPE, check=True, env=os.environ | {"BLOOD_TOOLCHAIN": "local"}).stdout)
    for name in programs:
        subprocess.run([tool, "build", name], check=True, stdout=subprocess.DEVNULL, env=os.environ | {"BLOOD_SOLANA_KEEP_IR": "1"})
        kept = sorted((d for d in os.scandir("build") if d.name.startswith(name + ".") and ".work." in d.name), key=lambda d: d.stat().st_mtime)
        shutil.copytree(kept[-1].path, f"{folder}/{name}")
        shutil.copy(f"build/{name}.so", f"{folder}/{name}/program.so")  # the build moved it there
        for d in kept:
            shutil.rmtree(d.path)
    for path in ("blood/bin/blood", clang, "platform-tools/llvm/bin/ld.lld"):
        os.makedirs(os.path.dirname(f"{folder}/home/{path}"), exist_ok=True)
        os.link(replay, f"{folder}/home/{path}")
    return os.environ | {"BLOOD_SOLANA_HOME": f"{folder}/home", "REPLAY": folder}

tool = os.path.abspath(sys.argv[1])
print(f"load before: {os.getloadavg()[0]:.2f}", file=sys.stderr)
rows = {"load": os.getloadavg()[0]}
with tempfile.TemporaryDirectory() as folder:
    replay = f"{folder}/replay"
    subprocess.run(["clang", "-O2", "-w", "-static", "-o", replay, os.path.join(os.path.dirname(__file__), "replay.c")], check=True)
    rows["real"] = measure({
        "start (help)": (["help"], 200),
        "build counter": (["build", "counter"], 15),
        "build lending": (["build", "lending"], 15),
        "build all": (["build"], 5),
        "test counter": (["test", "counter"], 7),
        "test lending": (["test", "lending"], 7),
        "test all": (["test"], 3),
        "verify counter": (["verify", "counter"], 7),
    }, dict(os.environ), "real")
    env = record(folder, ["counter", "lending"])
    rows["replayed"] = measure({
        "build counter": (["build", "counter"], 50),
        "build lending": (["build", "lending"], 50),
        "test counter": (["test", "counter"], 50),
        "test lending": (["test", "lending"], 50),
        "verify counter": (["verify", "counter"], 50),
    }, env, "replayed")
print(json.dumps(rows, indent=1))
