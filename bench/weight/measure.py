#!/usr/bin/env python3
"""usage: bench/weight/measure.py CHECKOUT WORK [setup|install|run|sizes]... >FILE.json

Measures what the framework weighs and how long its commands take, for the version in CHECKOUT, a clone that has never been
built. WORK is an empty folder (not a temporary one, so that parts can be repeated) that serves as the home folder: compilers,
crates and caches start from nothing there. Without a part, all four are measured, in that order.

  setup    scripts/setup.sh: bytes downloaded, time, disk
  install  scripts/install.sh: crates downloaded, time, disk
  run      the commands, in a new project and in CHECKOUT: median time, processor time and memory
  sizes    the installed files, the programs, and what git and `init` hand out

Memory is given twice: that of the largest process, and the most that all processes had together, in proportional shares and
looked at every 20 ms. Needs Linux, an idle machine, the network, git, curl and clang. Rust itself is rustup's and is not counted."""
import json, os, re, shutil, statistics, subprocess, sys, tempfile, threading, time

checkout, work = (os.path.abspath(p) for p in sys.argv[1:3])
parts = sys.argv[3:] or ["setup", "install", "run", "sizes"]
home = f"{work}/home"
cache = f"{home}/.cache/blood-solana"
for d in (home, f"{work}/shim"):
    os.makedirs(d, exist_ok=True)

env = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_") and k != "CARGO_TARGET_DIR"}
env |= {
    "RUSTUP_HOME": os.environ.get("RUSTUP_HOME", os.path.expanduser("~/.rustup")),
    "HOME": home, "CARGO_HOME": f"{home}/.cargo", "BLOOD_TOOLCHAIN": "local",
    "PATH": f"{work}/shim:{cache}/bin:" + os.environ["PATH"],
}

def disk(*paths):
    """Bytes on disk, each file once."""
    seen, total = set(), 0
    for path in paths:
        for folder, _, files in os.walk(path):
            for name in [".", *files]:
                s = os.lstat(os.path.join(folder, name))
                if (s.st_dev, s.st_ino) not in seen:
                    seen.add((s.st_dev, s.st_ino))
                    total += s.st_blocks * 512
    return total

def together(root):
    """Memory of `root` and everything below it, in proportional shares."""
    children, total = {}, 0
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                stat = open(f"/proc/{p}/stat").read()
                children.setdefault(int(stat[stat.rindex(")") + 2:].split()[1]), []).append(int(p))
            except OSError:
                pass
    left = [root]
    while left:
        p = left.pop()
        left += children.get(p, [])
        try:
            total += int(re.search(r"^Pss:\s+(\d+)", open(f"/proc/{p}/smaps_rollup").read(), re.M)[1])
        except (OSError, TypeError):
            pass
    return total

def once(argv, folder, watch=False):
    """Milliseconds, processor milliseconds, MB of the largest process, MB of all together (0 if not watched)."""
    with tempfile.TemporaryFile() as out:
        began = time.monotonic()
        child = subprocess.Popen(argv, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        most, done = [0], threading.Event()
        def look():
            while not done.wait(0.02):
                most[0] = max(most[0], together(child.pid))
        if watch:
            threading.Thread(target=look, daemon=True).start()
        _, status, used = os.wait4(child.pid, 0)
        wall = (time.monotonic() - began) * 1000
        done.set()
        child.returncode = os.waitstatus_to_exitcode(status)
        if child.returncode:
            out.seek(0)
            sys.exit(f"{argv} failed in {folder}:\n{out.read().decode()[-3000:]}")
    return wall, (used.ru_utime + used.ru_stime) * 1000, used.ru_maxrss / 1024, most[0] / 1024

rows = {}
def note(name, **what):
    rows[name] = what
    print(f"{name:<44} " + "  ".join(f"{k} {v:,}" for k, v in what.items()), file=sys.stderr, flush=True)

def job(name, argv, folder, runs, before=lambda: None):
    before()
    once(argv, folder)
    got = []
    for _ in range(runs):
        before()
        got.append(once(argv, folder))
    before()
    wall, cpu, largest, _ = (statistics.median(x) for x in zip(*got))
    # Apart, because looking costs time.
    note(name, ms=round(wall, 1), cpu_ms=round(cpu, 1), largest_mb=round(largest, 1), together_mb=round(once(argv, folder, True)[3], 1), runs=runs)

def edited(path, after, amount):
    """Changes what a program does each time, as an author would: after the line `after`, one more that refuses another number in `amount`."""
    text, n = open(path).read(), [0]
    assert text.count(f"\n{after}\n") == 1
    def change():
        n[0] += 1
        line = f"    if {amount} == {987654321000 + n[0]} {{ fail .Custom({7000 + n[0]}) }}"
        with open(path, "w") as f:
            f.write(text.replace(f"\n{after}\n", f"\n{after}\n{line}\n"))
    def restore():
        with open(path, "w") as f:
            f.write(text)
    return change, restore

command = f"{cache}/bin/blood-solana"
starter = f"{work}/tally"
tally = ("fn add(a: Add) needs { solana.Vm } fails { solana.ProgramError } {", "a.amount")
lending = ("    let (shares, paid) = deposit_shares(b, a.most)?", "shares")

if "setup" in parts:
    real = shutil.which("curl")
    with open(f"{work}/shim/curl", "w") as f:  # says how much each download was
        f.write(f"#!/bin/sh\nexec {real} -w '%{{stderr}}%{{size_download}} %{{url}}\\n' \"$@\" 2>>{work}/downloads\n")
    os.chmod(f"{work}/shim/curl", 0o755)
    shutil.rmtree(cache, ignore_errors=True)
    open(f"{work}/downloads", "w").close()
    wall, cpu, _, _ = once(["scripts/setup.sh"], checkout)
    os.remove(f"{work}/shim/curl")
    note("setup", ms=round(wall), cpu_ms=round(cpu), downloaded=sum(int(l.split()[0]) for l in open(f"{work}/downloads")), disk=disk(cache))

if "install" in parts:
    # Everything but the compilers and rustup starts from nothing.
    subprocess.run(["git", "clean", "-fdxq"], cwd=checkout, check=True)
    for d in (f"{home}/.cargo", f"{cache}/bin", f"{home}/.cache/blood"):
        shutil.rmtree(d, ignore_errors=True)
    before = disk(cache)
    once(["cargo", "fetch", "--locked", "--quiet"], checkout)  # the network's speed is not ours
    crates = disk(f"{home}/.cargo/registry/cache")
    wall, cpu, largest, _ = once(["scripts/install.sh"], checkout)
    left = disk(f"{home}/.cargo", f"{home}/.cache") - before + sum(disk(p) for p in (f"{checkout}/target", f"{checkout}/tools/.blood"))
    note("install", ms=round(wall), cpu_ms=round(cpu), largest_mb=round(largest), crates=crates, left_on_disk=left)

if "run" in parts:
    shutil.rmtree(starter, ignore_errors=True)
    once([command, "init", "tally"], work)
    source = f"{starter}/programs/blood/tally/tally.blood"
    if not os.path.exists(source):
        source = next(os.path.join(d, "tally.blood") for d, _, files in os.walk(starter) if "tally.blood" in files)
    job("start (help)", [command, "help"], starter, 100)
    change, restore = edited(source, *tally)
    def new():
        for d in ("build", ".blood"):
            shutil.rmtree(f"{starter}/{d}", ignore_errors=True)
    job("new project: first test", [command, "test"], starter, 5, new)
    job("new project: build, nothing changed", [command, "build"], starter, 11)
    job("new project: build after an edit", [command, "build"], starter, 11, change)
    job("new project: test after an edit", [command, "test"], starter, 11, change)
    restore()
    job("new project: test, nothing changed", [command, "test"], starter, 11)
    job("new project: verify", [command, "verify", "tally"], starter, 7)
    change, restore = edited(f"{checkout}/programs/blood/lending_app/lending_app.blood", *lending)
    job("lending_app: build after an edit", [command, "build", "lending_app"], checkout, 7, change)
    job("lending_app: test after an edit", [command, "test", "lending_app"], checkout, 5, change)
    restore()
    def fresh():
        for d in ("build", ".blood"):
            shutil.rmtree(f"{checkout}/{d}", ignore_errors=True)
    job("all programs: build from nothing", [command, "build"], checkout, 3, fresh)
    change, restore = edited(f"{checkout}/programs/blood/starter/starter.blood", *tally)
    job("all programs: build after an edit of one", [command, "build"], checkout, 3, change)
    restore()
    once([command, "build"], checkout)
    job("all programs: build, nothing changed", [command, "build"], checkout, 3)
    job("all programs: test, nothing changed", [command, "test"], checkout, 3)

if "sizes" in parts:
    note("installed", **{n.replace("-", "_"): os.path.getsize(f"{cache}/bin/{n}") for n in sorted(os.listdir(f"{cache}/bin"))})
    note("installed files with the compilers", disk=disk(cache))
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=checkout, stdout=subprocess.PIPE, check=True).stdout.decode().split("\0")
    note("checkout", files=len(listed) - 1, bytes=sum(os.path.getsize(f"{checkout}/{f}") for f in listed if f))
    note("a new project after its first test", disk=disk(starter))
    note("this checkout after building and testing", disk=disk(f"{checkout}/build", f"{checkout}/.blood"))
    programs = {f[:-3]: os.path.getsize(f"{checkout}/build/{f}") for f in sorted(os.listdir(f"{checkout}/build")) if f.endswith(".so")}
    note("programs", **programs, total=sum(programs.values()))
print(json.dumps(rows, indent=1))
