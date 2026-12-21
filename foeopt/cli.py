from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

from foeopt.legality import check, needed_two_lane_roads
from foeopt.loader import load_layout
from foeopt.model import Layout
from foeopt.router import route, RouteError
from foeopt.report import stats, road_diff, road_estimate
from foeopt.quality import format_quality
from foeopt.viz import render_html, render_comparison
from foeopt.packer import repack
from foeopt.localsearch import optimize
from foeopt.anneal import anneal
from foeopt.polish import polish


def _cmd_view(args) -> int:
    layout = load_layout(args.city, args.helper)
    html = render_html(layout)
    Path(args.out).write_text(html, encoding="utf-8")
    print(f"Wrote map to {args.out} ({len(layout.buildings)} buildings, "
          f"{len(layout.roads)} roads)")
    return 0


def _verified(candidate: Layout, source: Layout) -> bool:
    """Only complete, verified plans can be written as successful optimizations."""
    report = check(candidate, source)
    if not report.ok:
        reasons = [v["rule"] for v in report.violations] + report.unknown
        print(f"ERROR: {report.status} layout ({', '.join(reasons)})")
    return report.ok


def _cmd_roads(args) -> int:
    layout = load_layout(args.city, args.helper)
    try:
        optimized = route(layout, fixed=needed_two_lane_roads(layout))
    except RouteError as exc:
        print(f"ERROR: {exc}")
        return 2
    candidate = replace(layout, roads=optimized)
    # A greedy reroute can use more roads, or move them for no gain.
    # An unverified input cannot be used as the fallback.
    if len(optimized) >= len(layout.roads) and check(layout, layout).ok:
        candidate, optimized = layout, layout.roads
    elif not _verified(candidate, layout):
        return 1
    s = stats(layout, optimized)
    print("Road optimization (buildings fixed):")
    for k, v in s.items():
        print(f"  {k}: {v}")
    print(f"  {format_quality(candidate)}")
    html = render_html(layout, optimized_roads=optimized)
    Path(args.out).write_text(html, encoding="utf-8")
    print(f"Wrote map to {args.out}")
    if args.diff:
        Path(args.diff).write_text(json.dumps(road_diff(layout.roads, optimized), indent=2))
        print(f"Wrote diff to {args.diff}")
    return 0 if s["unsatisfied"] == 0 else 1


def _cmd_layout(args) -> int:
    import sys
    current = load_layout(args.city, args.helper)
    rbudget = _resolve_budget(args.budget, args.thorough)
    if args.lns is not None:
        from datetime import datetime

        from foeopt.lns import lns_polish

        flags_ignored = []
        if args.safe_placements:
            flags_ignored.append("--safe-placements")
        if args.th_stub_template:
            flags_ignored.append("--th-stub-template")
        if flags_ignored:
            print(f"warning: {'/'.join(flags_ignored)} ignored with --lns", file=sys.stderr)
        lns_res = lns_polish(current, repack_budget=rbudget,
                             anneal_budget=args.anneal_budget,
                             lns_budget=args.lns, seed=args.seed)
        res = lns_res.final
    elif args.polish:
        flags_ignored = []
        if args.safe_placements:
            flags_ignored.append("--safe-placements")
        if args.th_stub_template:
            flags_ignored.append("--th-stub-template")
        if flags_ignored:
            print(f"warning: {'/'.join(flags_ignored)} ignored with --polish", file=sys.stderr)
        res = polish(current, repack_budget=rbudget, anneal_budget=args.anneal_budget, seed=args.seed)
        print(f"  polished roads: {res.base_roads} -> {len(res.layout.roads)}")
    else:
        res = repack(current, budget_seconds=rbudget, seed=args.seed,
                     safe_placements=args.safe_placements,
                     th_stub_template=args.th_stub_template)
    # Preserve the documented partial-layout comparison and nonzero exit
    # for repacks with unplaced buildings.
    if not res.unplaced and not _verified(res.layout, current):
        return 1
    if args.lns is not None:
        out_dir = Path("output") / "lns"
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(args.city).stem
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        cmp_path = out_dir / f"{stem}-{stamp}.html"
        cmp_path.write_text(render_comparison(lns_res.base_layout, lns_res.final.layout),
                            encoding="utf-8")
        print(f"  lns roads: {lns_res.final.base_roads} -> {len(lns_res.final.layout.roads)}")
        print(f"lns: {lns_res.accepted}/{lns_res.rounds} corridor rewrites accepted | "
              f"before/after: {cmp_path}")
    s = stats(current, res.layout.roads)
    print("Full re-pack (Phase 2):")
    print(f"  buildings: {len(current.buildings)} | placed: "
          f"{len(res.layout.buildings)} | unplaced: {len(res.unplaced)}")
    print(f"  trials: {res.trials}")
    print(f"  current roads: {s['current_roads']} | optimized roads: {s['optimized_roads']}"
          f" | tiles_saved: {s['tiles_saved']}")
    print(f"  estimated optimal roads (target): {road_estimate(current)}")
    print(f"  {format_quality(res.layout)}")
    Path(args.out).write_text(render_comparison(current, res.layout), encoding="utf-8")
    print(f"Wrote before/after map to {args.out}")
    if res.unplaced:
        print(f"  WARNING: {len(res.unplaced)} buildings could not be placed "
              f"(city too dense for a full re-pack).")
        return 1
    return 0


def _resolve_budget(budget: float | None, thorough: bool) -> float:
    """Time budget in seconds: explicit --budget wins, else 120 (--thorough) or 30."""
    if budget is not None:
        return budget
    return 120.0 if thorough else 30.0


def _cmd_improve(args) -> int:
    current = load_layout(args.city, args.helper)
    budget = _resolve_budget(args.budget, args.thorough)
    if args.anneal:
        res = anneal(current, seed=args.seed, budget_seconds=budget)
        engine = "simulated annealing"
    else:
        res = optimize(current, budget_seconds=budget)
        engine = "hill-climbing"
    if not _verified(res.layout, current):
        return 1
    s = stats(current, res.layout.roads)
    print(f"Road optimization ({engine}):")
    print(f"  current roads: {s['current_roads']} | optimized roads: {s['optimized_roads']}"
          f" | tiles_saved: {s['tiles_saved']} | moves: {res.moves_applied}"
          f" | evaluated: {res.moves_evaluated}")
    print(f"  {format_quality(res.layout)}")
    Path(args.out).write_text(render_comparison(current, res.layout), encoding="utf-8")
    print(f"Wrote before/after map to {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="foeopt")
    sub = parser.add_subparsers(dest="command", required=True)

    p_view = sub.add_parser("view", help="render current city to HTML")
    p_view.add_argument("city")
    p_view.add_argument("helper", nargs="?", default=None)
    p_view.add_argument("-o", "--out", default="city.html")
    p_view.set_defaults(func=_cmd_view)

    p_roads = sub.add_parser("roads", help="minimize roads with buildings fixed")
    p_roads.add_argument("city")
    p_roads.add_argument("helper", nargs="?", default=None)
    p_roads.add_argument("-o", "--out", default="roads.html")
    p_roads.add_argument("--diff", default=None)
    p_roads.set_defaults(func=_cmd_roads)

    p_layout = sub.add_parser("layout", help="re-pack the whole city to minimize roads")
    p_layout.add_argument("city")
    p_layout.add_argument("helper", nargs="?", default=None)
    p_layout.add_argument("-o", "--out", default="layout.html")
    p_layout.add_argument("--thorough", action="store_true",
                          help="sweep more configurations (slower, better)")
    p_layout.add_argument("--budget", type=float, default=None,
                          help="time budget in seconds (overrides default/--thorough)")
    p_layout.add_argument("--seed", type=int, default=0,
                          help="RNG seed for the multi-start search (deterministic)")
    p_layout.add_argument("--polish", action="store_true",
                          help="refine the re-pack with annealing (lower roads)")
    p_layout.add_argument("--anneal-budget", type=float, default=120.0,
                          help="seconds for the anneal phase when --polish (default 120)")
    p_layout.add_argument("--safe-placements", action="store_true",
                          help="mask placements that wall off free space or seal a "
                               "consumer (experimental; A/B-gated, off by default; "
                               "repack mode only; ignored with --polish)")
    p_layout.add_argument("--th-stub-template", action="store_true",
                          help="explore an offset-Townhall + corner-stub constructor "
                               "template alongside plain corner-fit (experimental; "
                               "A/B-gated, off by default; repack mode only; ignored with --polish)")
    p_layout.add_argument("--lns", type=float, default=None, metavar="SECONDS",
                          help="corridor destroy-repair budget after polish "
                               "(implies --polish; writes a before/after HTML "
                               "under output/lns/; experimental, A/B-gated)")
    p_layout.set_defaults(func=_cmd_layout)

    p_improve = sub.add_parser("improve", help="lower roads via local-search building moves")
    p_improve.add_argument("city")
    p_improve.add_argument("helper", nargs="?", default=None)
    p_improve.add_argument("-o", "--out", default="improve.html")
    p_improve.add_argument("--thorough", action="store_true",
                           help="use a larger time budget (120s)")
    p_improve.add_argument("--budget", type=float, default=None,
                           help="time budget in seconds (overrides default/--thorough)")
    p_improve.add_argument("--anneal", action="store_true",
                           help="use simulated annealing instead of hill-climbing")
    p_improve.add_argument("--seed", type=int, default=0,
                           help="RNG seed for --anneal (deterministic)")
    p_improve.set_defaults(func=_cmd_improve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
