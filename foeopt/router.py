from __future__ import annotations

from collections import deque
from functools import lru_cache

from foeopt.legality import two_lane_connected, two_lane_tiles
from foeopt.model import Layout, _footprint_border
from foeopt.validate import connected_road_cells

_ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))


class RouteError(Exception):
    pass


def free_cells(layout: Layout) -> set[tuple[int, int]]:
    return set(layout.region.cells) - layout.occupied_cells()


@lru_cache(maxsize=1 << 17)
def _consumer_th_distance(
    fx: int, fy: int, fw: int, fl: int, thx: int, thy: int
) -> int:
    """Min Manhattan distance from a consumer's border to the Townhall anchor.

    This is the consumer sort key in route(); it depends only on the consumer
    footprint and the Townhall anchor, both of which are stable across the search
    (the Townhall never moves and a single-building move changes one consumer), so
    memoizing collapses it to an O(1) lookup on repeats. Pure function => the sort
    order is unchanged (verified by the route() golden-corpus oracle)."""
    return min(
        (abs(cx - thx) + abs(cy - thy) for (cx, cy) in _footprint_border(fx, fy, fw, fl)),
        default=0,
    )


def _bfs_path(
    candidates: set[tuple[int, int]],
    starts: set[tuple[int, int]],
    targets: set[tuple[int, int]],
    neighbours: dict | None = None,
) -> list[tuple[int, int]] | None:
    """Shortest path through `candidates` from any start to any target.

    Starts are cells already in the tree (or Townhall-root cells). Returns the
    list of cells on the path (including the reached target, excluding starts
    that are already roads). None if unreachable.
    """
    if starts & targets:
        return []  # a target is already connected
    # The free cells are constant for every consumer of this layout. Discover
    # their neighbours lazily and preserve the original BFS tie breaking.
    if neighbours is None:
        neighbours = {}
    queue = deque(starts)
    parent = dict.fromkeys(starts)
    while queue:
        cell = queue.popleft()
        adjacent = neighbours.get(cell)
        if adjacent is None:
            x, y = cell
            adjacent = [(x + dx, y + dy) for dx, dy in _ORTHO
                        if (x + dx, y + dy) in candidates]
            neighbours[cell] = adjacent
        for n in adjacent:
            if n in parent:
                continue
            parent[n] = cell
            if n in targets:
                path = [n]
                while parent[cell] is not None:
                    path.append(cell)
                    cell = parent[cell]
                path.reverse()
                return path
            queue.append(n)
    return None


def _articulation_points(
    roads: dict[tuple[int, int], int], th_border: set[tuple[int, int]]
) -> set[tuple[int, int]]:
    """Road cells whose removal disconnects another road cell from the Townhall.

    Iterative Tarjan over the road graph plus a virtual root connected to the
    road cells bordering the Townhall. The virtual root is never returned.
    """
    if len(roads) <= 1:
        return set()

    root = ("__townhall_root__",)  # sentinel distinct from any (x, y) cell
    adj: dict[object, list[object]] = {}
    for c in roads:
        cx, cy = c
        adj[c] = [(cx + dx, cy + dy) for dx, dy in _ORTHO
                  if (cx + dx, cy + dy) in roads]
    roots = [c for c in roads if c in th_border]
    adj[root] = list(roots)
    for c in roots:
        adj[c] = adj[c] + [root]

    disc: dict[object, int] = {}
    low: dict[object, int] = {}
    art: set[tuple[int, int]] = set()
    timer = 0
    root_children = 0

    stack: list[tuple[object, object, object]] = [(root, None, iter(adj[root]))]
    disc[root] = low[root] = timer
    timer += 1
    while stack:
        node, parent, it = stack[-1]
        advanced = False
        for nb in it:
            if nb == parent:
                continue
            if nb in disc:
                low[node] = min(low[node], disc[nb])
            else:
                if node == root:
                    root_children += 1
                disc[nb] = low[nb] = timer
                timer += 1
                stack.append((nb, node, iter(adj[nb])))
                advanced = True
                break
        if not advanced:
            stack.pop()
            if stack:
                p = stack[-1][0]
                low[p] = min(low[p], low[node])
                if p != root and stack[-1][1] is not None and low[node] >= disc[p]:
                    art.add(p)
    if root_children > 1:
        art.add(root)
    art.discard(root)
    return art


def route(
    layout: Layout, *, free: set[tuple[int, int]] | None = None,
    fixed: dict[tuple[int, int], int] | None = None,
) -> dict[tuple[int, int], int]:
    """Greedy SPH Steiner road tree for `layout`, pruned to the minimal set.

    `free` is an optional precomputed set of free (unoccupied, in-region) cells. It
    MUST equal free_cells(layout); callers that mutate one building at a time can
    maintain it by an O(footprint) delta instead of paying the O(all-buildings)
    rebuild here. route() treats it read-only, so the same output is produced as
    when free is None (asserted by the incremental-scoring oracle in tests).

    `fixed` are road cells that must be kept with their level (the two-lane 2x2
    tiles chosen by the placement). They seed the tree and are never pruned. When
    `fixed` is given, a road_level-2 building must touch a fixed level-2 cell:
    the router never fakes two-lane access with a 1x1 level-2 cell. Without
    `fixed`, the legacy behaviour applies, and the legality gate rejects it."""
    if layout.townhall is None:
        raise RouteError("layout has no townhall")

    candidates = free_cells(layout) if free is None else free
    th_roots = layout.townhall.footprint.border_cells() & candidates
    if not th_roots:
        raise RouteError("townhall has no free adjacent cell to root the network")

    # Seed the tree with all Townhall-root cells (brief §1: "tree starts as the
    # set of free cells adjacent to the Townhall footprint").
    tree: set[tuple[int, int]] = set(th_roots)
    levels: dict[tuple[int, int], int] = {cell: 1 for cell in th_roots}
    lane = set()
    if fixed:
        if not fixed.keys() <= candidates or two_lane_tiles(fixed) is None:
            raise RouteError("fixed roads must fit the free cells and use complete tiles")
        levels.update(fixed)
        seeded = Layout(layout.region, layout.buildings, layout.townhall, levels)
        lane = two_lane_connected(seeded)
        # A detached tile is still kept, but cannot supply a building until
        # connected. Only level-2 paths can supply level-2 consumers.
        if len(lane) == len(fixed):
            tree |= set(fixed)
        else:
            tree.update(connected_road_cells(seeded))

    thx, thy = layout.townhall.footprint.x, layout.townhall.footprint.y
    consumers = sorted(
        layout.road_needing(),
        key=lambda b: _consumer_th_distance(
            b.footprint.x, b.footprint.y, b.footprint.width, b.footprint.length, thx, thy
        ),
    )

    neighbours = {}
    for b in consumers:
        if fixed is not None and b.road_level >= 2:
            if b.footprint.border_cells().isdisjoint(lane):
                raise RouteError(f"no connected two-lane tile touches {b.name} ({b.entity_id})")
            continue
        targets = b.footprint.border_cells() & candidates
        if not targets:
            raise RouteError(f"no free border cell for {b.name} ({b.entity_id})")
        # already covered by an existing connected tree cell?
        connector = next((t for t in targets if t in tree), None)
        if connector is None:
            path = _bfs_path(candidates, tree, targets, neighbours)
            if path is None:
                raise RouteError(f"cannot reach {b.name} ({b.entity_id})")
            for cell in path:
                tree.add(cell)
                levels.setdefault(cell, 1)
            connector = path[-1]
        levels[connector] = max(levels.get(connector, 1), b.road_level)

    return _prune(layout, levels, keep=set(fixed or ()))


def _prune(
    layout: Layout,
    roads: dict[tuple[int, int], int],
    keep: set[tuple[int, int]] = frozenset(),
) -> dict[tuple[int, int], int]:
    """Remove redundant road cells, keeping every consumer connected & covered.

    Removing a non-articulation point cannot disconnect any other reachable
    cell. Compute reachability once and track the remaining service options
    per building. Preserve the deterministic reverse cell deletion order.
    """
    th_border = layout.townhall.footprint.border_cells() if layout.townhall else set()
    roads = dict(roads)
    connected = connected_road_cells(Layout(layout.region, layout.buildings,
                                             layout.townhall, roads))
    protected = set(keep)
    users = {}
    for b in layout.road_needing():
        border = b.footprint.border_cells()
        options = {c for c in border if c in connected and roads[c] >= b.road_level}
        if not options:
            # Preserve the old behaviour on a partially disconnected input.
            protected.update(border)
        elif len(options) == 1:
            protected.update(options)
        else:
            for c in options:
                users.setdefault(c, []).append(options)

    ordered = sorted(roads.keys() - protected, reverse=True)
    while True:
        art = None
        for cell in ordered:
            if cell in protected or cell not in roads:
                continue
            if cell in connected:
                x, y = cell
                degree = int(cell in th_border) + sum(
                    (x + dx, y + dy) in roads for dx, dy in _ORTHO)
                # A leaf is always safe. Build the cut set only on demand.
                if degree > 1:
                    if art is None:
                        art = _articulation_points(roads, th_border)
                    if cell in art:
                        continue
            del roads[cell]
            for options in users.get(cell, ()):
                options.remove(cell)
                if len(options) == 1:
                    protected.update(options)
            break
        else:
            return roads
