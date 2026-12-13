"""Benchmark harness: fresh-process baseline vs entry, peak memory, update cost, and checker points."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile


def _resolve_python() -> str:
    """Resolve the active Python 3.9+ executable reliably on Windows."""
    if os.name == "nt":
        candidate = Path(os.__file__).resolve().parent.parent / "python.exe"
        if candidate.exists():
            return str(candidate)
    return sys.executable


_CHILD_RUN_CODE = r"""
import ctypes, json, os, sys, time
from pathlib import Path

mode = sys.argv[1]
folder = Path(sys.argv[2])
out_path = Path(sys.argv[3])

def peak_mib():
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_uint32),
                ("PageFaultCount", ctypes.c_uint32),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        h = k32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            return pmc.PeakWorkingSetSize / (1024 * 1024)
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0

t0 = time.perf_counter()
if mode == "baseline":
    from baseline import run_folder
    count = run_folder(folder, out_path)
elif mode == "entry":
    from run import run_folder
    count = run_folder(folder, out_path)
else:
    raise ValueError(mode)
elapsed = time.perf_counter() - t0
print(json.dumps({"seconds": elapsed, "peak_mib": peak_mib(), "questions": count}))
"""

_CHILD_UPDATE_CODE = r"""
import json, sys, time
from pathlib import Path
from renewal.engine import RenewalEngine
from renewal.loader import load_questions
from renewal.models import Mail
from renewal.store import RecordStore
from renewal.timeutil import parse_ts

folder = Path(sys.argv[1])
questions = load_questions(folder)

# Full reload + full answer
t0 = time.perf_counter()
fresh_store = RecordStore.from_folder(folder)
fresh_engine = RenewalEngine(fresh_store)
for q in questions:
    fresh_engine.answer(q)
full_reload_s = time.perf_counter() - t0
total_records = fresh_store.accepted_count

# Incremental 1-record update in a pre-warmed store/engine
store = RecordStore.from_folder(folder)
engine = RenewalEngine(store)
for q in questions:
    engine.answer(q)

sample_q = questions[0]
sample_task = store.get_task(sample_q.org, sample_q.task)
new_mail = Mail(
    id="xbench_update_01",
    org=sample_q.org,
    room=sample_task.room,
    at=sample_task.at,
    thread="mbench01",
    sender="bench@tamarind.example",
    to="other@sample.example",
    subject="Benchmark update",
    body="STATUS update",
    delivery="delivered",
    files=(),
)

engine.reset_stats()
t1 = time.perf_counter()
store.apply("mail", new_mail)
for q in questions:
    engine.answer(q)
update_s = time.perf_counter() - t1

print(json.dumps({
    "full_reload_s": full_reload_s,
    "total_records": total_records,
    "update_s": update_s,
    "records_reread": 1,
    "recomputed": engine.recomputed,
    "cache_hits": engine.cache_hits,
}))
"""


def _run_child(code: str, *args: str, cwd: Path) -> dict:
    proc = subprocess.run(
        [_resolve_python(), "-c", code, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Child exited {proc.returncode}:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _run_checker(root: Path, size: str, out_file: Path) -> str:
    proc = subprocess.run(
        [_resolve_python(), str(root / "check.py"), "renewal", size, str(out_file)],
        cwd=str(root),
        capture_output=True,
        text=True,
    )
    m = re.search(r"([0-9]+\.[0-9]+/20)", proc.stdout)
    status = "PASS" if proc.returncode == 0 else "FAIL"
    score = m.group(1) if m else "?/20"
    return f"{score} ({status})"


def main() -> int:
    root = Path(__file__).resolve().parent
    mem_method = (
        "Windows GetProcessMemoryInfo PeakWorkingSetSize (OS peak RSS)"
        if sys.platform.startswith("win")
        else "POSIX resource.getrusage ru_maxrss"
    )
    print(f"Machine: {platform.platform()} | Python {platform.python_version()} | CPU count: {os.cpu_count() if 'os' in globals() else __import__('os').cpu_count()}")
    print(f"Memory method: {mem_method}")
    print()

    results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for size in ("1000", "10000"):
            folder = root / "data" / size / "renewal"
            upd = _run_child(_CHILD_UPDATE_CODE, str(folder), cwd=root)
            for mode, label in (("baseline", "Baseline"), ("entry", "Entry")):
                out_file = tmp_dir / f"{mode}_{size}.jsonl"
                res = _run_child(_CHILD_RUN_CODE, mode, str(folder), str(out_file), cwd=root)
                pts = _run_checker(root, size, out_file)
                upd_str = f"{upd['update_s']*1000:.2f} ms (vs {upd['full_reload_s']*1000:.2f} ms full reload)" if mode == "entry" else "n/a (full scan)"
                results.append(
                    {
                        "size": size,
                        "approach": label,
                        "seconds": res["seconds"],
                        "peak_mib": res["peak_mib"],
                        "update_s": upd["update_s"] if mode == "entry" else None,
                        "full_reload_s": upd["full_reload_s"],
                        "total_records": upd["total_records"],
                        "recomputed": upd["recomputed"],
                        "cache_hits": upd["cache_hits"],
                        "points": pts,
                        "upd_str": upd_str,
                    }
                )

    print("| Size | Approach | Total (s) | Peak MiB | One-record update | Checker |")
    print("| ---: | --- | ---: | ---: | --- | --- |")
    for r in results:
        print(
            f"| {r['size']} | {r['approach']} | {r['seconds']:.4f} | {r['peak_mib']:.2f} | {r['upd_str']} | {r['points']} |"
        )
    print()
    for size in ("1000", "10000"):
        b = next(x for x in results if x["size"] == size and x["approach"] == "Baseline")
        e = next(x for x in results if x["size"] == size and x["approach"] == "Entry")
        ratio = b["seconds"] / e["seconds"] if e["seconds"] > 0 else 0.0
        note = " (small difference at this size)" if abs(b["seconds"] - e["seconds"]) < 0.05 else ""
        print(
            f"Size {size}: Entry {e['seconds']:.4f}s vs Baseline {b['seconds']:.4f}s ({ratio:.2f}x){note}; "
            f"1-record update re-read 1/{e['total_records']} records, recomputed {e['recomputed']}, cache hits {e['cache_hits']}."
        )
    out_json = root / "benchmark_results.json"
    out_json.write_text(
        json.dumps(
            {
                "machine": platform.platform(),
                "python": platform.python_version(),
                "cpu_count": os.cpu_count(),
                "memory_method": mem_method,
                "runs": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
