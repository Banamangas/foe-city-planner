"""Every legal layout a run finds, not just the improvements: the player can
browse the alternatives at (or near) the best road count."""
from __future__ import annotations

from dataclasses import replace

from foeopt.free_space import free_rank
from foeopt.legality import check as check_legality
from foeopt.model import Layout
from foeopt.stats import city_stats


def moved_count(layout: Layout, reference: Layout) -> int:
    """Buildings the player has to pick up and place again: those whose spot
    differs from the reference city, and those that are new to it."""
    before = {b.entity_id: (b.footprint.x, b.footprint.y) for b in reference.buildings}
    return sum(1 for b in layout.buildings
               if before.get(b.entity_id) != (b.footprint.x, b.footprint.y))


def layout_to_dict(layout: Layout) -> dict:
    """Serialize a validated Layout to the compact dict format for SSE/API."""
    return {
        # [x, y, level]: level 2 marks a two-lane tile cell (older readers
        # that destructure [x, y] keep working).
        "roads": [[x, y, lvl] for (x, y), lvl in sorted(layout.roads.items())],
        "buildings": {str(b.entity_id): [b.footprint.x, b.footprint.y,
                                         b.footprint.width, b.footprint.length]
                      for b in layout.buildings},
    }


def layout_from_dict(data, reference: Layout) -> Layout:
    """Undo `layout_to_dict` for a layout of the `reference` city. Raises
    ValueError on malformed data; the caller still checks the game's rules."""
    try:
        roads = {(x, y): level for x, y, level in data["roads"]}
        spots = {int(eid): (x, y) for eid, (x, y, _w, _l) in data["buildings"].items()}
        numbers = [n for (x, y), level in roads.items() for n in (x, y, level)]
        numbers += [n for spot in spots.values() for n in spot]
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("not a layout") from exc
    if any(type(n) is not int for n in numbers) or not set(roads.values()) <= {1, 2}:
        raise ValueError("not a layout")
    if spots.keys() != {b.entity_id for b in reference.buildings}:
        raise ValueError("the layout has other buildings than the city")
    buildings = [replace(b, footprint=replace(b.footprint, x=spots[b.entity_id][0],
                                              y=spots[b.entity_id][1]))
                 for b in reference.buildings]
    return Layout(reference.region, buildings,
                  next((b for b in buildings if b.is_townhall), None), roads,
                  catalog_known=reference.catalog_known)


def layout_key(layout: Layout):
    """Distinguish both road levels and building geometry, regardless of order."""
    return (frozenset(layout.roads.items()),
            frozenset((b.entity_id, b.footprint, b.needs_road, b.road_level)
                      for b in layout.buildings))


class LayoutCollector:
    """Keeps the `cap` legal, distinct layouts with the fewest roads.

    `offer` is cheap for a layout that cannot be kept (seen before, or no
    better than the worst kept one with the store full); the legality check and
    the stats run only for a layout that would be admitted. `count` is the
    number of layouts admitted over the run, evicted ones included."""

    def __init__(self, reference: Layout, *, military: str,
                 off_road: frozenset[int], cap: int = 30,
                 extra: dict | None = None) -> None:
        self.reference = reference
        self.military = military
        self.off_road = off_road
        self.cap = cap
        self.extra = extra
        self.count = 0
        # Once evicted, a layout can never beat the new worst road count.
        # Only the keys of currently retained entries need to stay in memory.
        self._kept: dict[tuple, dict] = {}

    def would_keep(self, layout: Layout) -> bool:
        """Cheap pre-check: False when `offer` would surely drop this layout
        on its road count (store full of layouts at least as good)."""
        return (len(self._kept) < self.cap
                or len(layout.roads) < self._kept[self._worst()]["achieved"])

    def offer(self, layout: Layout, k: int | None, achieved: int,
              packed: bool = False) -> dict | None:
        """The new entry, or None if the layout is not kept. `packed`: the
        layout comes from the free-space packing. It has as many roads as the
        best one, so it is admitted even when the store is full of ties."""
        if achieved != len(layout.roads) or not (packed or self.would_keep(layout)):
            return None
        if packed and len(self._kept) == self.cap == 1:
            winner = self.entries()[0]
            if achieved > winner["achieved"]:
                return None
        key = layout_key(layout)
        if key in self._kept:
            return None
        leg = check_legality(layout, self.reference, military=self.military,
                             off_road=self.off_road).as_dict()
        if leg["status"] != "valid":
            return None
        leg["military"] = self.military
        entry = {"id": self.count, "k": k, "achieved": achieved,
                 "stats": city_stats(layout, reference=self.reference),
                 "moved": moved_count(layout, self.reference),
                 "legality": leg, **layout_to_dict(layout),
                 **(self.extra or {})}
        if packed:
            entry["packed"] = True
        self.count += 1
        if len(self._kept) >= self.cap:
            del self._kept[self._worst(protect_best=packed)]
        self._kept[key] = entry
        return entry

    def _worst(self, protect_best: bool = False) -> tuple:
        """Keep the best road result even among packed alternatives."""
        best = min(self._kept.values(), key=_entry_order) if protect_best else None

        def order(key):
            e = self._kept[key]
            if not protect_best:
                return e["achieved"], not e.get("packed"), e["id"]
            return e is not best, not e.get("packed"), *_entry_order(e)
        return max(self._kept, key=order)

    def entries(self) -> list[dict]:
        """Fewest roads first, then the best free space, then the order found."""
        return sorted(self._kept.values(), key=_entry_order)


def _entry_order(e):
    stats = e["stats"]
    space = free_rank(stats["free_rect"], stats["wasted_cells"], stats["free_area"])
    return e["achieved"], *(-n for n in space), e["id"]
