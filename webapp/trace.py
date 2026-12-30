"""Player-facing phases, best roads over time and distinct layout totals.

Heartbeats carry the counts and per-level diagnostics. Candidate geometry
stays local to the search.
"""
from __future__ import annotations

import threading
import time

# classify_level outcomes (foeopt.roads_first) -> what the app shows.
LEVEL_OUTCOMES = ("FEASIBLE", "INFEASIBLE", "INCONCLUSIVE", "UNDERSAMPLED")


class RunTrace:
    def __init__(self, start: float | None = None) -> None:
        self.start = time.monotonic() if start is None else start
        self._lock = threading.Lock()
        self._phases: list[list] = []        # [t, name]
        self._history: list[list] = []       # [t, roads, phase]
        self._levels: dict[int, str] = {}    # road count -> outcome
        self._last_k: int | None = None
        self._roads = 0
        self._packings: int | None = None

    def roads(self, count: int) -> None:
        with self._lock:
            self._roads = count

    def packings(self, count: int) -> None:
        with self._lock:
            self._packings = count

    def _t(self, now: float | None) -> float:
        return round((time.monotonic() if now is None else now) - self.start, 1)

    def phase(self, name: str, now: float | None = None) -> None:
        with self._lock:
            if not self._phases or self._phases[-1][1] != name:
                self._phases.append([self._t(now), name])

    def improvement(self, roads: int, now: float | None = None) -> None:
        with self._lock:
            if self._history and roads >= self._history[-1][1]:
                return
            phase = self._phases[-1][1] if self._phases else None
            self._history.append([self._t(now), int(roads), phase])

    def level(self, k: int, outcome: str) -> None:
        with self._lock:
            self._levels[int(k)] = outcome if outcome in LEVEL_OUTCOMES else "INCONCLUSIVE"
            self._last_k = int(k)

    def as_dict(self) -> dict:
        with self._lock:
            return {"phases": [list(p) for p in self._phases],
                    "history": [list(h) for h in self._history],
                    # JSON keys are strings; keep them sorted for stable output.
                    "levels": {str(k): v for k, v in sorted(self._levels.items())},
                    "road_layouts": self._roads,
                    "packing_layouts": self._packings,
                    "last_level": self._last_k}
