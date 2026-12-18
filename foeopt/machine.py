"""Size the solver's parallelism to the machine it runs on."""
from __future__ import annotations

import os

MAX_THREADS = 12
FULL_THREADS = 12


def total_memory_gb() -> float | None:
    """Physical memory in GB, or None when it cannot be determined."""
    try:
        if os.name == "nt":
            import ctypes

            class _MemStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MemStatus()
            status.dwLength = ctypes.sizeof(_MemStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return status.ullTotalPhys / 1024 ** 3
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return pages * page_size / 1024 ** 3
    except Exception:
        return None


# Below this many solver threads the app polishes the uploaded city before the
# search (RoadsFirstSearch.rebase_first). Measured 2026-12-17 on a 4-core box,
# 4 x 1 threads, 300 s: FR16 71 -> 68, darkzig from a 102-road start 93 -> 92,
# FR17 106 and darkzig 90 equal; first better layout at ~18 s instead of 117-167 s.
# The "use the whole computer" switch keeps it on at any thread count: measured
# 2026-12-18 on a 12-thread laptop (6 x 2), FR16 reached 67 at 5-7 s with it
# against 67 only at 88-96 s without, and darkzig ended 90 and 88 against 90-92.
REBASE_FIRST_BELOW = FULL_THREADS
REBASE_FIRST_S = 20.0


def pick_parallelism(logical_cpus: int | None, mem_gb: float | None = None,
                     all_cores: bool = False) -> dict:
    """Workers / probe workers that leave the machine some headroom.

    all_cores: the player asked for the whole computer (no headroom). Up to 4
    threads that means one CP-SAT thread per worker: measured 2026-12-17 on a
    4-core box at 300 s, 4 x 1 gave FR16 71, 71 against 73, 72 for today's 1 x 2
    (FR17 and darkzig equal)."""
    n = 2 if logical_cpus is None else max(1, logical_cpus)
    headroom = 0 if all_cores else (max(2, n // 4) if n > 2 else 1)
    budget = max(1, min(MAX_THREADS, n - headroom))
    probe_workers = 2 if budget >= 2 else 1
    if all_cores and budget <= 4:
        probe_workers = 1
    workers = budget // probe_workers
    threads = workers * probe_workers
    return {
        "workers": workers,
        "probe_workers": probe_workers,
        "threads": threads,
        "logical_cpus": logical_cpus,
        "reduced": threads < FULL_THREADS,
        "all_cores": all_cores,
        # what all_cores would give (the app offers the switch when it adds threads)
        "all_cores_threads": (min(MAX_THREADS, n) if not all_cores else threads),
        "rebase_first": (REBASE_FIRST_S if threads < REBASE_FIRST_BELOW or all_cores
                         else 0.0),
        "warn": n < 4 or (mem_gb is not None and mem_gb < 4),
    }


def machine_info(all_cores: bool = False) -> dict:
    return pick_parallelism(os.cpu_count(), total_memory_gb(), all_cores=all_cores)
