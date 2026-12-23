#!/usr/bin/env python3
"""usage: bench/tools/measure.py BLOOD_SOLANA_BINARY

Runs one build of the command-line tool through the same jobs and prints what each cost: the median
wall time of the runs, the CPU time and the peak memory of the largest process. Run it on an idle
machine, once per binary, from the repository."""
import json, os, statistics, sys, time

def once(argv):
    null = os.open(os.devnull, os.O_RDWR)
    started = time.perf_counter()
    pid = os.fork()
    if pid == 0:
        for fd in (0, 1, 2):
            os.dup2(null, fd)
        os.execv(argv[0], argv)
    _, status, use = os.wait4(pid, 0)
    wall = time.perf_counter() - started
    os.close(null)
    if status != 0:
        sys.exit(f"{argv} failed")
    # ru_maxrss of wait4 is this process and the children it waited for, whichever was largest.
    return wall * 1000, (use.ru_utime + use.ru_stime) * 1000, use.ru_maxrss / 1024

tool = os.path.abspath(sys.argv[1])
jobs = {
    "start (help)": (["help"], 200),
    "build counter": (["build", "counter"], 15),
    "build lending": (["build", "lending"], 10),
    "test counter": (["test", "counter"], 5),
    "test lending": (["test", "lending"], 5),
    "verify counter": (["verify", "counter"], 5),
}
rows = {}
for name, (args, runs) in jobs.items():
    once([tool, *args])
    got = [once([tool, *args]) for _ in range(runs)]
    wall, cpu, memory = (statistics.median(x) for x in zip(*got))
    rows[name] = {"wall_ms": round(wall, 2), "cpu_ms": round(cpu, 2), "peak_mb": round(memory, 1), "runs": runs}
    print(f"{name:<16} {wall:>9.2f} ms  {cpu:>9.2f} ms cpu  {memory:>7.1f} MB peak", file=sys.stderr)
print(json.dumps(rows, indent=1))
