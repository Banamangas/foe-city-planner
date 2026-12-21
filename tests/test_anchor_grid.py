"""Check placement masks against independent per-footprint tests, including order."""
import random

from foeopt.anchor_grid import AnchorGrid
from foeopt.model import Building, Footprint, contact_cells


def test_masks_match_rectangles_and_contact_in_scan_order():
    rng = random.Random(724)
    for _ in range(120):
        x0, y0 = rng.randint(-20, 20), rng.randint(-20, 20)
        width, height = rng.randint(2, 20), rng.randint(2, 15)
        grid = AnchorGrid(x0, y0, x0 + width - 1, y0 + height - 1)
        cells = [(x, y) for y in range(y0, y0 + height) for x in range(x0, x0 + width)]
        free = {c for c in cells if rng.random() < 0.88}
        # Contact can be independent of occupancy (two-lane tiles, soft roads).
        roads = {c for c in cells if rng.random() < 0.12}
        free_bits, road_bits = grid.mask(free), grid.mask(roads)
        for w, h in [(1, 1), (rng.randint(1, 6), rng.randint(1, 6)), (width + 1, 1),
                     (1, height + 1)]:
            b = Building(10, "a", "g", Footprint(0, 0, w, h), True, 1, False, None, None, "a")
            fits = [(x, y) for x, y in cells if Footprint(x, y, w, h).cells() <= free]
            assert list(grid.cells(grid.fits(free_bits, w, h))) == fits
            for contact in (None, frozenset(), frozenset({(-1, 0), (0, h)})):
                b.contact = contact
                expected = [(x, y) for x, y in fits if contact_cells(b, x, y) & roads]
                assert list(grid.cells(grid.adjacent(free_bits, road_bits, b))) == expected


def test_neighbour_does_not_wrap_or_touch_diagonally():
    grid = AnchorGrid(0, 0, 2, 2)
    b = Building(1, "b", "g", Footprint(0, 0, 1, 1), True, 1, False, None, None, "b")
    free = grid.mask({(0, 1), (1, 1), (2, 1)})
    assert list(grid.cells(grid.adjacent(free, grid.mask({(2, 0)}), b))) == [(2, 1)]


def test_most_contacts_preserves_all_ties_including_walls():
    rng = random.Random(681)
    grid = AnchorGrid(0, 0, 12, 9)
    cells = [(x, y) for y in range(10) for x in range(13)]
    for w, h in ((1, 1), (2, 4), (7, 2), (12, 1)):
        border = Footprint(0, 0, w, h).border_cells()
        for _ in range(15):
            free = {c for c in cells if rng.random() < 0.9}
            twins = {c for c in cells if c not in free and rng.random() < 0.6}
            fits = [(x, y) for x, y in cells if Footprint(x, y, w, h).cells() <= free]
            if not fits:
                continue
            tight = grid.most_contacts(grid.mask(fits), ~grid.mask(free), border)
            best = grid.most_contacts(tight, grid.mask(twins), border)
            scores = {}
            for x, y in fits:
                edge = Footprint(x, y, w, h).border_cells()
                scores[x, y] = (len(edge - free), len(edge & twins))
            maximum = max(scores.values())
            assert list(grid.cells(tight)) == [c for c in fits if scores[c][0] == maximum[0]]
            assert list(grid.cells(best)) == [c for c in fits if scores[c] == maximum]
