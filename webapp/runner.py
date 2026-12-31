from __future__ import annotations

import queue
import threading
import time
import uuid
from array import array

from foeopt.free_space import (
    Packed, free_cells, free_rank, gather_free_space, largest_area, largest_rect, packing_workers, wasted_cells,
)
from foeopt.legality import check as check_legality
from foeopt.model import Layout
from foeopt.stats import city_stats
from foeopt.roads_first import RoadsFirstSearch
from foeopt.grouping import group_same_type
from webapp.collector import LayoutCollector, layout_key, layout_to_dict
from webapp.trace import RunTrace


# The packing step (foeopt/free_space.py) comes off the end of the time box only
# in boxes this long; `packing_extra` is added after any box.
PACKING_MIN_BOX_S = 300.0
# Layouts compared before packing the most promising ones, and how many roads
# more than the best one they may have.
MAX_LEADERS = 30
PACKING_MORE_ROADS = 3
# Packed layouts shown at the best road count.
PACKING_RESULTS = 4


# A repack asked for by the player: places tried at least, and layouts returned at most.
REPACK_ATTEMPTS = 4
REPACK_RESULTS = 3


def free_space_facts(free: set) -> dict:
    return {"free_rect": list(largest_rect(free)), "wasted_cells": len(wasted_cells(free)),
            "free_area": largest_area(free)}


def packing_sources(leaders: list[tuple[Layout, int]], limit: int,
                    originals: dict[int, tuple] | None = None) -> list[tuple[Layout, int]]:
    """Which layouts to pack, fewest roads first in line: the one with the best
    free space of each road count, then the second of each, and so on."""
    by_roads: dict[int, list] = {}
    for lay, k in leaders:
        free = free_cells(lay)
        rank = free_rank(largest_rect(free), len(wasted_cells(free)), largest_area(free))
        if originals is not None:
            n = len(lay.roads)
            originals[n] = max(originals.get(n, ()), rank)
        by_roads.setdefault(len(lay.roads), []).append((rank, lay, k))
    line = []
    for n, group in by_roads.items():
        group.sort(key=lambda c: c[0], reverse=True)
        line += [(place, n, lay, k) for place, (_, lay, k) in enumerate(group)]
    line.sort(key=lambda c: c[:2])
    return [(lay, k) for _, _, lay, k in line[:limit]]


def worth_showing(found: list[Packed], fewest: int,
                  originals: dict[int, tuple] | None = None) -> list[Packed]:
    """Fewest roads first, best free space first. A layout with more roads must
    beat the free space of every one with fewer."""
    out: list[Packed] = []
    for p in sorted(sorted(found, key=lambda p: p.rank, reverse=True),
                    key=lambda p: len(p.layout.roads)):
        n = len(p.layout.roads)
        if (len(out) < PACKING_RESULTS if n == fewest else
                all(p.rank > rank for roads, rank in (originals or {}).items() if roads < n)
                and all(p.rank > o.rank for o in out)):
            out.append(p)
    return out


def packing_seconds(packing: float, extra: float, time_box: float, left: float) -> float:
    """How long to pack: the run's own share, within what is `left` of the
    box, plus the extra time the player asked for."""
    own = min(packing, max(0.0, left)) if time_box >= PACKING_MIN_BOX_S else 0.0
    return own + extra


def _parse_range(spec: str):
    """"off" -> None; "3,4" -> (3, 4). The UI passes strings; the search wants a
    tuple or None so the feature stays off by default."""
    if not spec or spec == "off":
        return None
    lo, hi = spec.split(",")
    return (int(lo), int(hi))


def _parse_pitches(spec: str):
    """"off" -> None (the generator's built-in range); "12-18" -> (12,...,18)."""
    if not spec or spec == "off":
        return None
    lo, hi = spec.split("-")
    return tuple(range(int(lo), int(hi) + 1))


def _parse_modes(spec: str):
    """'off' means emit every mode, i.e. the historical generator behaviour."""
    if not spec or spec == "off":
        return None
    return (spec,)


class JobBusy(RuntimeError):
    """Another optimisation is still running (one active job at a time)."""

    def __init__(self, job_id: str):
        super().__init__(f"an optimisation is already running ({job_id}); stop it first")
        self.job_id = job_id


class JobManager:
    # Admission control: every run already uses workers x probe_workers solver
    # threads, so a second concurrent run would only halve both. One at a time.
    MAX_ACTIVE = 1
    # Saved layouts live in SQLite. Retain the last few in-memory runs for
    # reconnects, and keep an open response alive until the browser closes it.
    MAX_FINISHED = 8

    def __init__(self) -> None:
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def _admit(self) -> tuple[str, dict]:
        """Register a new running job, or raise JobBusy."""
        start = time.monotonic()
        state = {"state": "running", "start": start, "end": None,
                 "result": None, "error": None,
                 "phase": None, "layouts_found": 0, "trace": RunTrace(start)}
        job = {"state": state, "stop_event": threading.Event(),
               "improvements": queue.Queue(), "layouts": queue.Queue(),
               # repack jobs: attempt number -> its latest state
               "attempts": {}, "streams": 0}
        with self._lock:
            active = [jid for jid, j in self._jobs.items()
                      if j["state"]["state"] == "running"]
            if len(active) >= self.MAX_ACTIVE:
                raise JobBusy(active[0])
            job_id = uuid.uuid4().hex
            self._jobs[job_id] = job
        return job_id, job

    def submit_repack(self, source: Layout, reference: Layout, *, seconds: float,
                      threads: int, k: int | None = None, seed: int = 0,
                      military: str = "connect",
                      off_road: frozenset[int] = frozenset(),
                      edit_info: dict | None = None) -> str:
        """Group the free squares of one layout the player picked, roads
        untouched. The attempts can be watched live (`changed_attempts`);
        the result holds the layouts better than `source`, best first."""
        job_id, job = self._admit()
        state, stop = job["state"], job["stop_event"].is_set
        collector = LayoutCollector(reference, military=military, off_road=off_road,
                                    extra=edit_info)

        def on_step(n, attempt):
            # Reconnects need only the best picture, never a worker's search state.
            best = attempt.city.build(attempt.best)
            stats = city_stats(best, reference=reference)
            snapshot = {"attempt": n, "step": attempt.step, "stats": stats,
                        **{k: stats[k] for k in ("free_rect", "wasted_cells", "free_area")},
                        **layout_to_dict(best)}
            with self._lock:
                job["attempts"][n] = snapshot

        def worker():
            try:
                state["phase"] = "packing"
                before = free_space_facts(free_cells(source))
                found = gather_free_space(source, seconds=seconds, threads=threads,
                                          targets=max(REPACK_ATTEMPTS, threads),
                                          seed=seed, should_stop=stop, on_step=on_step,
                                          on_count=state["trace"].packings)
                for p in found:
                    if collector.count >= REPACK_RESULTS:
                        break
                    collector.offer(self._tidy(p.layout, reference, military, off_road),
                                    k, len(source.roads), packed=True)
                entries = collector.entries()
                state["layouts_found"] = len(entries)
                self._finish(state, "done", result={"before": before, "layouts": entries})
            except Exception as exc:
                self._finish(state, "error", error=f"{type(exc).__name__}: {exc}")
            finally:
                job["improvements"].put(None)

        threading.Thread(target=worker, daemon=True).start()
        return job_id

    def changed_attempts(self, job_id: str, seen: dict[int, int]) -> list[dict]:
        """The packing attempts that moved on since the last call; `seen`
        (attempt number -> step) is the caller's memory and is updated. The
        map and figures describe the same best placement."""
        with self._lock:
            job = self._jobs.get(job_id)
            snapshots = sorted(job["attempts"].items()) if job else []
        out = []
        for n, snapshot in snapshots:
            if seen.get(n) != snapshot["step"]:
                seen[n] = snapshot["step"]
                out.append(snapshot)
        return out

    @staticmethod
    def _tidy(lay: Layout, reference: Layout, military: str,
              off_road: frozenset[int]) -> Layout:
        """Identical buildings side by side: same spots, same roads, only which
        building stands where changes (foeopt/grouping.py)."""
        try:
            out = group_same_type(lay, reference)
            # Belt and braces: never publish a grouping the game refuses.
            if out is not lay and check_legality(
                    out, reference, military=military, off_road=off_road).status == "invalid":
                return lay
            return out
        except Exception:
            return lay

    def submit(self, layout: Layout, *, time_box: float, patterns: int = 200,
               probe_limit: float = 60.0, workers: int = 4,
               probe_workers: int = 4, th_anchors: str = "full",
               k_start="auto", concurrent_levels: int = 1,
               seed_polish: int = 0, symmetry_breaking: bool = False,
               pattern_family: str = "comb", stub_priority: bool = False,
               lane_cap: int | None = None, warm_start: bool = False,
               warm_start_budget: float = 30.0,
               quality_index_band: str = "off", lane_pitches: str = "off",
               exact_repair: float = 0.0, comb_modes: str = "alternate",
               objective_limit: float = 0.0,
               objective_polish: float = 0.0,
               exact_finish: bool = False,
               polish_top: int = 3,
               polish_parallel: int = 0,
               polish_threads: int | None = None,
               exact_finish_workers: int = 0,
               probe_model: str = "position",
               military: str = "connect",
               off_road: frozenset[int] = frozenset(),
               rebase_s: float = 0.0,
               rebase_iterate: bool = False,
               road_witness: bool = False,
               fillers_in_model: bool = False,
               seed_input: bool = False,
               trim_roads: bool = False,
               scheduler: str = "batch",
               early_publish: bool = False,
               closure: str = "bfs",
               union_polish: float = 0.0,
               union_m: int = 3,
               mutation_polish: bool = False,
               mutation_reserve: float = 0.0,
               mutation_starts: int = 1,
               mutation_reserve_min_box: float = 0.0,
               rebase_first: float = 0.0,
               skeleton_rank: bool = False,
               relaxed_probe: bool = False,
               spacing_draws: bool = False,
               full_lanes: bool = False,
               packing: float = 0.0,
               packing_extra: float = 0.0,
               edit_info: dict | None = None) -> str:
        """Start a RoadsFirstSearch in a background thread and return its id.

        Keyword names match webapp.params.OPTION_SPECS one for one, so the
        Flask layer can splat parse_options() straight in here. `edit_info`
        (plan E: buildings to store, buildings added) rides along on every
        published layout and on the result; `layout` is then the EDITED city,
        which every result is legality-checked against. `off_road`: entity ids
        the player keeps off the road (not an option spec; /api/optimize
        builds it from `keep_unconnected`).
        """
        job_id, job = self._admit()
        state, stop_event = job["state"], job["stop_event"]
        improvements, layouts, trace = job["improvements"], job["layouts"], state["trace"]

        last_legality: dict = {}
        # What the user was actually shown. A dropped improvement (illegal, or
        # a count that does not match its roads) never reaches the stream, so
        # the final report must not quote its count either.
        published: dict = {"achieved": None, "dropped": 0}
        collector = LayoutCollector(layout, military=military, off_road=off_road,
                                  extra=edit_info)

        # The layouts to pack from: published ones at or near the best road
        # count, the player's own city included when nothing beats it.
        leaders: list = []

        def lead(lay, k):
            leaders.append((lay, k))
            fewest = min(len(l.roads) for l, _ in leaders)
            leaders[:] = [c for c in leaders if len(c[0].roads) <= fewest + PACKING_MORE_ROADS]
            if len(leaders) > MAX_LEADERS:
                leaders.remove(max(leaders, key=lambda c: len(c[0].roads)))

        grouped: dict = {}
        last_offer = None

        def tidy(lay):
            # Cached, since the best layouts reach both callbacks.
            key = layout_key(lay)
            if key not in grouped:
                if len(grouped) > 64:
                    grouped.clear()
                grouped[key] = self._tidy(lay, layout, military, off_road)
            return grouped[key]

        # Keep exact keys only while the worker is running. Distinguish Town
        # Hall anchors, but ignore generator settings, retries and road order.
        networks = set()

        def count_network(th, roads):
            cells = array("i", (v for cell in sorted(roads) for v in cell)).tobytes()
            with self._lock:
                networks.add((th, cells))
                trace.roads(len(networks))

        def on_pattern(pattern):
            count_network(pattern.th, pattern.roads)

        def on_layout(lay, k, achieved):
            nonlocal last_offer
            # One fit can shrink the network or produce a different legal
            # route before the worker returns its final probe result.
            if lay.townhall is not None:
                count_network(lay.townhall.footprint, lay.roads)
            # Every validated layout the search finds, not only improvements;
            # each kept one is streamed as a "layout" event.
            if collector.would_keep(lay):
                lay = tidy(lay)
            entry = collector.offer(lay, k, achieved)
            state["layouts_found"] = collector.count
            last_offer = (lay, entry)
            if entry is not None:
                lead(lay, k)
                layouts.put(entry)

        def on_improvement(best_layout, k, achieved):
            best_layout = tidy(best_layout)
            # The search normally offers the same checked object to both
            # callbacks. Reuse its serialized payload. Seeds arrive alone.
            entry = last_offer[1] if last_offer and last_offer[0] is best_layout else None
            if entry is not None and entry["k"] == k and entry["achieved"] == achieved:
                imp = {name: value for name, value in entry.items() if name not in ("id", "moved")}
            else:
                leg = check_legality(best_layout, layout, military=military,
                                     off_road=off_road).as_dict()
                if leg["status"] == "invalid" or achieved != len(best_layout.roads):
                    published["dropped"] += 1
                    return
                leg["military"] = military
                imp = {"k": k, "achieved": achieved, "legality": leg,
                       "stats": city_stats(best_layout, reference=layout),
                       **layout_to_dict(best_layout)}
                if edit_info:
                    imp.update(edit_info)
            last_legality.clear()
            last_legality.update(imp["legality"])
            published["achieved"] = imp["achieved"]
            if entry is None:
                lead(best_layout, k)
            trace.improvement(imp["stats"]["roads"])
            improvements.put(imp)

        def on_status(k, level_status, probes_done, probes_total):
            trace.level(k, level_status)

        def on_phase(name):
            state["phase"] = name
            trace.phase(name)

        def should_stop():
            return stop_event.is_set()

        def pack(seconds):
            """Group the free squares of the best layouts, roads untouched, and
            publish the results as further layouts. A failure here is reported
            but never costs the player the search's own layouts."""
            deadline = time.monotonic() + seconds
            info = {"seconds": round(seconds, 1), "layouts": 0,
                    "before": [0, 0], "after": [0, 0]}
            try:
                on_phase("packing")
                threads = packing_workers(workers * probe_workers)
                # The best layout gets its full choice of places; layouts with
                # more roads only use threads that would sit idle.
                targets = [max(2, min(4, threads))]
                targets += [2] * ((threads - targets[0]) // 2)
                originals = {}
                for entry in collector.entries():
                    stats = entry["stats"]
                    originals.setdefault(entry["achieved"], free_rank(
                        stats["free_rect"], stats["wasted_cells"], stats["free_area"]))
                sources = packing_sources(leaders, len(targets), originals)
                fewest = len(sources[0][0].roads)
                before = list(largest_rect(free_cells(sources[0][0])))
                info.update(roads=fewest, before=before, after=before)
                remaining = deadline - time.monotonic()
                if remaining <= 0 or should_stop():
                    return info
                found = gather_free_space([lay for lay, _ in sources], seconds=remaining,
                                          threads=threads, targets=targets,
                                          should_stop=should_stop, on_count=trace.packings)
                reported = False
                for p in worth_showing(found, fewest, originals):
                    n = len(p.layout.roads)
                    entry = collector.offer(tidy(p.layout), sources[p.source][1], n, packed=True)
                    if entry is None:
                        continue
                    if n == fewest and not reported:
                        reported = True
                        # Best first: the advanced page shows it.
                        info["after"] = list(p.rect)
                        improvements.put({name: value for name, value in entry.items()
                                          if name not in ("id", "moved")})
                    info["layouts"] += 1
                    layouts.put(entry)
            except Exception as exc:
                info["error"] = f"{type(exc).__name__}: {exc}"
            state["layouts_found"] = collector.count
            return info

        def worker():
            try:
                # The repack that produces the CP-SAT placement hints runs here,
                # not in the request thread, so /api/optimize returns immediately.
                # The warm start is charged AGAINST the user's time box, not
                # added on top of it. It used to run entirely outside the box --
                # a 60 s request with warm_start on took 90 s minimum. The user
                # asked for a total budget; every phase spends from it.
                hint_layout = None
                search_box = time_box
                if warm_start:
                    from foeopt.packer import repack
                    spent = min(warm_start_budget, max(1.0, time_box * 0.5))
                    t_ws = time.monotonic()
                    hint_layout = repack(layout, budget_seconds=spent).layout
                    search_box = max(1.0, time_box - (time.monotonic() - t_ws))
                search = RoadsFirstSearch(
                    layout, time_box=search_box, patterns=patterns,
                    probe_limit=probe_limit, workers=workers,
                    probe_workers=probe_workers, th_anchors=th_anchors,
                    k_start=k_start, concurrent_levels=concurrent_levels,
                    seed_polish=seed_polish, symmetry_breaking=symmetry_breaking,
                    pattern_family=pattern_family, stub_priority=stub_priority,
                    lane_cap=lane_cap, hint_layout=hint_layout,
                    quality_index_band=_parse_range(quality_index_band),
                    lane_pitches=_parse_pitches(lane_pitches),
                    exact_repair=exact_repair,
                    comb_modes=_parse_modes(comb_modes),
                    objective_limit=objective_limit,
                    objective_polish=objective_polish,
                    exact_finish=exact_finish,
                    polish_top=polish_top,
                    polish_parallel=polish_parallel,
                    polish_threads=polish_threads,
                    exact_finish_workers=exact_finish_workers,
                    probe_model=probe_model,
                    military=military,
                    off_road=off_road,
                    rebase_s=rebase_s,
                    rebase_iterate=rebase_iterate,
                    road_witness=road_witness,
                    fillers_in_model=fillers_in_model,
                    seed_input=seed_input,
                    trim_roads=trim_roads,
                    scheduler=scheduler,
                    early_publish=early_publish and scheduler == "queue",
                    closure=closure,
                    union_polish=union_polish,
                    union_m=union_m,
                    mutation_polish=mutation_polish,
                    mutation_reserve=mutation_reserve,
                    mutation_starts=mutation_starts,
                    mutation_reserve_min_box=mutation_reserve_min_box,
                    rebase_first=rebase_first,
                    skeleton_rank=skeleton_rank,
                    relaxed_probe=relaxed_probe,
                    spacing_draws=spacing_draws,
                    full_lanes=full_lanes,
                )
                res = search.run(on_improvement=on_improvement,
                                 on_status=on_status,
                                 on_pattern=on_pattern,
                                 should_stop=should_stop,
                                 on_phase=on_phase,
                                 on_layout=on_layout)
                pack_s = packing_seconds(packing, packing_extra, time_box,
                                         state["start"] + time_box - time.monotonic())
                if pack_s > 0 and leaders and not should_stop():
                    res["packing"] = pack(pack_s)
                res["layouts"] = collector.entries()
                if last_legality:
                    res["legality"] = dict(last_legality)
                if published["dropped"]:
                    # Keep the report in step with the last published layout:
                    # its road count and its legality verdict describe the same map.
                    res["search_best_achieved"] = res.get("best_achieved")
                    res["best_achieved"] = published["achieved"]
                    res["dropped_improvements"] = published["dropped"]
                if edit_info:
                    res["edits"] = edit_info
                self._finish(state, "done", result=res)
            except Exception as exc:
                self._finish(state, "error", error=f"{type(exc).__name__}: {exc}")
            finally:
                # Wake a stream waiting for a possible next improvement.
                improvements.put(None)

        threading.Thread(target=worker, daemon=True).start()
        return job_id

    def _finish(self, state: dict, final: str, result=None, error=None) -> None:
        """Publish the terminal state atomically: readers holding the lock see
        either 'running' or the complete (state, result, error, end) snapshot,
        never 'done' with a result still missing."""
        with self._lock:
            state.update(result=result, error=error, end=time.monotonic(), state=final)
            self._trim_finished()

    def _trim_finished(self) -> None:
        """Called with the lock held. Admission order is completion order."""
        finished = [jid for jid, job in self._jobs.items()
                    if job["state"]["state"] != "running"]
        for jid in finished[:-self.MAX_FINISHED]:
            if not self._jobs[jid]["streams"]:
                del self._jobs[jid]

    def open_stream(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return False
            job["streams"] += 1
            return True

    def close_stream(self, job_id: str) -> None:
        with self._lock:
            self._jobs[job_id]["streams"] -= 1
            self._trim_finished()

    def snapshot(self, job_id: str) -> dict | None:
        """One coherent view of a job, or None if unknown."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            st = job["state"]
            end = st["end"] if st["end"] is not None else time.monotonic()
            return {"state": st["state"], "elapsed": round(end - st["start"], 1),
                    "error": st["error"], "result": st["result"],
                    "stopped": job["stop_event"].is_set(),
                    "phase": st["phase"], "layouts_found": st["layouts_found"],
                    "trace": st["trace"].as_dict() if st.get("trace") else None}

    def pop_improvement(self, job_id: str, timeout: float = 0.1) -> dict | None:
        return self._pop(job_id, "improvements", timeout)

    def pop_layout(self, job_id: str, timeout: float = 0.0) -> dict | None:
        """The next kept layout entry (see LayoutCollector), or None."""
        return self._pop(job_id, "layouts", timeout)

    def _pop(self, job_id: str, channel: str, timeout: float) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            return None
        try:
            if timeout <= 0:
                return job[channel].get_nowait()
            return job[channel].get(timeout=timeout)
        except queue.Empty:
            return None

    def status(self, job_id: str) -> dict:
        snap = self.snapshot(job_id)
        if snap is None:
            return {"state": "error", "elapsed": 0, "error": "unknown job"}
        return {k: snap[k] for k in ("state", "elapsed", "error", "phase",
                                    "layouts_found", "trace")}

    def result(self, job_id: str) -> dict | None:
        snap = self.snapshot(job_id)
        return None if snap is None else snap["result"]

    def is_done(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            return job is None or job["state"]["state"] != "running"

    def exists(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._jobs

    def stop(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is not None:
            job["stop_event"].set()

    def stop_all(self) -> None:
        """Ask every job that is not done to stop."""
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            if job["state"]["state"] not in ("done", "error"):
                job["stop_event"].set()

    def any_running(self) -> bool:
        with self._lock:
            return any(j["state"]["state"] == "running" for j in self._jobs.values())

    def elapsed(self, job_id: str) -> float:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            return 0.0
        state = job["state"]
        return (state["end"] if state["end"] is not None else time.monotonic()) - state["start"]
