# Laptop plan: polish first, use the whole computer (2026-12-17)

Measured on a 4-core Xeon at 2.1 GHz with one thread per core (close to a low-end
laptop), and with 2 cores pinned by `taskset`. BEST_PRESET, improve mode (the uploaded
city is the start, `seed_input`), on cities rebuilt from `docs/records` by
`scripts/alt_solvers/rebuild_city.py` (branch `claude/project-thread-67p482`). Every
layout passed `legality.check` + `is_valid`. One run at a time. Rows:
`docs/experiments/2026-12-17-laptop-runs.jsonl`.

## Why: where a laptop run's 300 s goes

- The walk ends at ~80 s (300 - exact 15 - objective 90 - mutation 120), on any machine.
- On 4 threads, 75-85% of the walk's worker time is cancelled tasks: FR17 at 1x2
  dispatched 11 of 189 queued tasks, 6 cut off (55 of 72 worker-s); at 4x1, 18 of 24
  cut off (245 of 287 worker-s).
- On FR16 and FR17 every road won came from the polish phases, at 140-210 s.

## Results (roads; start / best record in brackets)

| arm (4 cores, 300 s) | FR16 (76/66) | FR17 (108/102) | darkzig (90/87) | darkzig from a 102-road start |
|---|---|---|---|---|
| today, 1x2 | 73, 72 | 106, 106 | 90 | - |
| 2x2 | 72, 72 | 105 | 90 | - |
| 4x1 | 71, 71 | 106, 106 | 90 | 93 |
| 4x1 + `rebase_first=20` | **68** | 106 | 90 | **92** |
| 4x1 + skip the walk | 69 | 106 | 90 | 98 |
| 4x1, 12 s probes, 2 levels | - | 106 | - | - |
| 4x1, polish-heavy reserves | 72 | - | - | - |
| 4x1 + `rebase_first`, 600 s | 68 | 106 | - | - |
| 2 cores: 1x1 / 2x1 | 72 / 73 | - | - | - |

First better layout with `rebase_first`: 17-19 s (FR16 70, FR17 107, weak darkzig 98),
against 117-167 s today.

## Decisions

- **`rebase_first` (new engine option, s):** rebased polish of the seeded city before the
  walk, capped at a quarter of the box, charged to the box. Never worse in 4 pairs, better
  in 2. The app sets 20 s when the machine gets fewer than 12 solver threads
  (`machine.REBASE_FIRST_BELOW`); a request can override it. Not measured on a desktop,
  so the desktop keeps 0.
- **"Use the whole computer" (`all_cores` in /api/optimize):** no headroom; up to 4
  threads it is N x 1. Offered as a switch (off by default) only when it adds threads,
  since the computer is slow while it runs. Desktop result unchanged: 6x2 is the cap
  (12 threads) either way.
- **Skip the walk on small machines: rejected.** Equal or better from near-optimal starts,
  but 5 roads worse (98 vs 93) from a weaker start: the walk is what finds a new topology.
- **Longer default box on laptops: not changed.** 600 s gave the same roads as 300 s on
  FR16 and FR17 with 4 threads.

## Caveats

1-2 runs per arm; same-config noise is +/-1-3 roads. Rebuilt cities carry no chains.
A laptop with hyper-threading may behave differently at N x 1.
