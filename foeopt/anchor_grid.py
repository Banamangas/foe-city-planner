"""Placement geometry shared by the road search and skeleton ranking."""
from __future__ import annotations

from collections.abc import Iterable, Iterator

from foeopt.model import Building, contact_cells

Cell = tuple[int, int]


class AnchorGrid:
    """One bit per cell in row-major order, with a one-cell margin on all sides.

    Shifting a mask aligns a neighbour with every anchor at once. Padding keeps
    the left and right neighbours from wrapping between rows and lets the outer
    wall count as blocked when packing decorations.
    """

    def __init__(self, x0: int, y0: int, x1: int, y1: int):
        self.x0, self.y0 = x0 - 1, y0 - 1
        self.width, self.height = x1 - x0 + 1, y1 - y0 + 1
        self.stride = self.width + 2

    def mask(self, cells: Iterable[Cell]) -> int:
        """Encode cells inside the box. Padding bits stay clear."""
        x0, y0, stride = self.x0, self.y0, self.stride
        x1, y1 = x0 + self.width, y0 + self.height
        bits = 0
        for x, y in cells:
            if x0 < x <= x1 and y0 < y <= y1:
                bits |= 1 << ((y - y0) * stride + x - x0)
        return bits

    def cells(self, bits: int) -> Iterator[Cell]:
        """Keep the original y-then-x order of the solver's variables."""
        while bits:
            first = bits & -bits
            row, col = divmod(first.bit_length() - 1, self.stride)
            yield self.x0 + col, self.y0 + row
            bits ^= first

    def fits(self, free: int, width: int, height: int) -> int:
        """Top-left anchors with a completely free rectangle."""
        if width > self.width or height > self.height:
            return 0
        row = free
        for dx in range(1, width):
            row &= free >> dx
        fits = row
        for dy in range(1, height):
            fits &= row >> (dy * self.stride)
        return fits

    def shifted(self, bits: int, dx: int, dy: int) -> int:
        """Bit at (x, y) is the input bit at (x + dx, y + dy)."""
        offset = dy * self.stride + dx
        return bits >> offset if offset >= 0 else bits << -offset

    def adjacent(self, free: int, targets: int, b: Building) -> int:
        """Free anchors touching a target on this building's permitted edge."""
        fits = self.fits(free, b.footprint.width, b.footprint.length)
        if not fits:
            return 0
        touch = 0
        for dx, dy in contact_cells(b, 0, 0):
            touch |= self.shifted(targets, dx, dy)
        return fits & touch

    def most_contacts(self, candidates: int, targets: int, border: Iterable[Cell]) -> int:
        """Keep all anchors with the largest number of border cells in targets."""
        if not targets or candidates.bit_count() <= 1:
            return candidates
        # at_least[n] marks the anchors with >= n hits so far. Update high
        # counts first so a border cell cannot contribute twice to one anchor.
        at_least = [candidates]
        for dx, dy in border:
            hit = candidates & self.shifted(targets, dx, dy)
            if not hit:
                continue
            extra = at_least[-1] & hit
            for n in range(len(at_least) - 1, 0, -1):
                at_least[n] |= at_least[n - 1] & hit
            if extra:
                at_least.append(extra)
        return at_least[-1]
