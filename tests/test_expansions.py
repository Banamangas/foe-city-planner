"""Expansion plots on a made-up 5×4 map whose corners can never be built on."""
import pytest

from foeopt.expansions import expansions

CORNERS = [{}, {"x": 16}, {"y": 12}, {"x": 16, "y": 12}]
START = {"x": 4, "y": 4, "width": 8, "length": 8}


def city(*unlocked, blocked=CORNERS):
    return {"mapData": [START, *unlocked], "blockedAreas": blocked}


def test_plots_split_into_unlocked_locked_and_blocked():
    e = expansions(city())
    assert (e["width"], e["height"]) == (5, 4)
    assert e["unlocked"] == [(1, 1), (1, 2), (2, 1), (2, 2)]
    assert len(e["blocked"]) == 4 and len(e["locked"]) == 5 * 4 - 4 - 4


def test_unlocking_one_plot_lowers_the_count_by_one():
    before, after = expansions(city()), expansions(city({"y": 4, "width": 4, "length": 4}))
    assert set(before["locked"]) - set(after["locked"]) == {(0, 1)}
    # An area listed twice is still one plot.
    assert after == expansions(city(*[{"y": 4, "width": 4, "length": 4}] * 2))


def test_a_fully_expanded_city_has_nothing_left():
    rest = [{"x": x * 4, "y": y * 4, "width": 4, "length": 4} for x, y in expansions(city())["locked"]]
    assert expansions(city(*rest))["locked"] == []


@pytest.mark.parametrize("payload", [
    {}, {"mapData": [START]}, city(blocked=[]), city(blocked="no"), city(blocked=[None]),
    city({"x": 5, "width": 4, "length": 4}), city({"width": 4}), city({"width": True, "length": 4}),
    city({"x": 20, "width": 4, "length": 4}),   # beyond the known map
    city({"width": 4, "length": 4}),            # unlocked and blocked at once
])
def test_an_unclear_map_is_unknown_never_a_guess(payload):
    assert expansions(payload) is None


def test_a_partial_boundary_cannot_establish_the_plot_count():
    assert expansions(city(blocked=CORNERS[1:])) is None
    assert expansions(city(blocked=[CORNERS[-1]])) is None
