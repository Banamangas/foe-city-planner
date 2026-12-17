"""Experimental drop-in for roads_first._probe_position (harness-only, no
production change): the same position model, but each class may place FEWER
members and the objective maximises the placed area. SAT iff everything is
placed; UNSAT as soon as CP-SAT proves the bound is below the total area.

install() monkeypatches foeopt.roads_first in this process; worker processes
forked afterwards inherit it.
"""
from __future__ import annotations

import time

from foeopt import roads_first as rf


def probe_position_maxplace(pattern, region, consumers, *, probe_limit, probe_workers=1,
                            solver_overrides=None, diag=None, fillers=None):
    from ortools.sat.python import cp_model
    t0 = time.monotonic()
    m = cp_model.CpModel()
    built = rf._position_model(pattern, region, consumers, m=m, fillers=fillers)
    if built is None:
        if diag is not None:
            diag.update(reason="no_anchor", cand_s=round(time.monotonic() - t0, 3),
                        solve_s=0.0, branches=0, conflicts=0)
        return ("UNSAT", None)
    m, lits, classes = built
    rows = {frozenset(v.Index() for _, v in row): key for key, row in lits.items()
            if key != rf.LANE_KEY}
    for c in m.Proto().constraints:
        if c.has_linear() and frozenset(c.linear.vars) in rows:
            c.linear.domain[0] = 0                   # sum == n  ->  0 <= sum <= n
    terms, total = [], 0
    for key, row in lits.items():
        if key == rf.LANE_KEY:
            continue
        terms += [key[0] * key[1] * v for _, v in row]
        total += key[0] * key[1] * len(classes[key])
    m.Maximize(sum(terms))
    if diag is not None:
        diag.update(cand_s=round(time.monotonic() - t0, 3),
                    opts_total=sum(len(r) for r in lits.values()))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = probe_workers
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = probe_limit
    for key, value in (solver_overrides or {}).items():
        setattr(solver.parameters, key, value)

    def on_bound(b):
        if b < total - 0.5:
            solver.stop_search()
    solver.best_bound_callback = on_bound

    class Stop(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            if self.ObjectiveValue() >= total - 0.5:
                self.StopSearch()
    t1 = time.monotonic()
    with rf._cancellable(solver):
        st = solver.Solve(m, Stop())
    has = st in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    if diag is not None:
        diag.update(reason="search", solve_s=round(time.monotonic() - t1, 3),
                    branches=solver.NumBranches(), conflicts=solver.NumConflicts(),
                    solver_status=solver.status_name(st), total=total,
                    best=solver.ObjectiveValue() if has else None,
                    bound=solver.BestObjectiveBound())
    if has and solver.ObjectiveValue() >= total - 0.5:
        return ("SAT", rf._position_solution(solver, lits, classes))
    if solver.BestObjectiveBound() < total - 0.5 or st == cp_model.OPTIMAL:
        return ("UNSAT", None)
    return ("UNKNOWN", None)


def install():
    rf._probe_position = probe_position_maxplace
