"""The position probe on a plain SAT solver (CaDiCaL via pysat): the CP-SAT
model is built as in production, exported, and translated to CNF.

Only the constraint kinds the position model uses are supported: bool_or,
bool_and (with enforcement), at_most_one, exactly_one and sum(bools) == n.
"""
from __future__ import annotations

import threading
import time

from pysat.card import CardEnc, EncType
from pysat.formula import IDPool
from pysat.solvers import Solver

from foeopt import roads_first as rf

_KINDS = ("bool_or", "bool_and", "at_most_one", "exactly_one", "linear")


def _lit(i: int) -> int:
    return i + 1 if i >= 0 else i   # proto: -v-1 is NOT v; pysat: -(v+1)


def to_cnf(proto, card_enc=EncType.seqcounter, amo_enc=EncType.seqcounter):
    nv = len(proto.variables)
    pool = IDPool(start_from=nv + 1)
    clauses = []
    for i, v in enumerate(proto.variables):
        d = list(v.domain)
        if d == [1, 1]:
            clauses.append([i + 1])
        elif d == [0, 0]:
            clauses.append([-(i + 1)])
    for c in proto.constraints:
        kind = next((k for k in _KINDS if getattr(c, "has_" + k)()), None)
        enf = [-_lit(e) for e in c.enforcement_literal]
        if kind == "bool_or":
            clauses.append(enf + [_lit(x) for x in c.bool_or.literals])
        elif kind == "bool_and":
            for x in c.bool_and.literals:
                clauses.append(enf + [_lit(x)])
        elif kind in ("at_most_one", "exactly_one"):
            lits = [_lit(x) for x in getattr(c, kind).literals]
            assert not enf
            if len(lits) <= 6:
                cnf = CardEnc.atmost(lits, 1, vpool=pool, encoding=EncType.pairwise)
            else:
                cnf = CardEnc.atmost(lits, 1, vpool=pool, encoding=amo_enc)
            clauses += cnf.clauses
            if kind == "exactly_one":
                clauses.append(lits)
        elif kind == "linear":
            lin = c.linear
            assert not enf and all(a == 1 for a in lin.coeffs), "only sum(bools)==n"
            dom = list(lin.domain)
            lo, hi = dom[0], dom[-1]
            lits = [_lit(x) for x in list(lin.vars)]
            if lo == hi:
                cnf = CardEnc.equals(lits, lo, vpool=pool, encoding=card_enc)
            else:
                cnf = CardEnc.atmost(lits, hi, vpool=pool, encoding=card_enc)
                clauses += cnf.clauses
                cnf = CardEnc.atleast(lits, lo, vpool=pool, encoding=card_enc)
            clauses += cnf.clauses
        else:
            raise ValueError(f"unsupported constraint {kind}")
    return clauses


def sat_probe(pattern, region, consumers, limit, solver_name="cadical195", diag=None,
              card_enc=EncType.seqcounter):
    from ortools.sat.python import cp_model
    t0 = time.monotonic()
    built = rf._position_model(pattern, region, consumers, m=cp_model.CpModel())
    if built is None:
        return "UNSAT"
    m, lits, classes = built
    clauses = to_cnf(m.Proto(), card_enc=card_enc)
    t1 = time.monotonic()
    with Solver(name=solver_name, bootstrap_with=clauses) as s:
        timer = threading.Timer(limit, s.interrupt)
        timer.start()
        res = s.solve_limited(expect_interrupt=True)
        timer.cancel()
        if diag is not None:
            diag.update(build_s=round(t1 - t0, 3), solve_s=round(time.monotonic() - t1, 3),
                        clauses=len(clauses), stats=s.accum_stats())
    return {True: "SAT", False: "UNSAT", None: "UNKNOWN"}[res]
