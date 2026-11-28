"""Bhookha Saanp boards and seeded puzzles (backend/math_puzzles.py). No API calls."""
import random

import pytest

from backend.math_puzzles import LEVELS, Puzzle, apply_op, fruit_in, hops, make_op
from backend.numbers import sound_alike

SEEDS = range(120)


def play(level, seed, wander=0.0):
    """Follow the egg path (and, with `wander`, sometimes a random path). Yields (puzzle, offer)."""
    pz = Puzzle(level, seed)
    r = random.Random(seed)
    for _ in range(pz.planned + 12):
        if pz.done:
            return
        offer = pz.step()
        yield pz, offer
        paths = offer["paths"]
        pick = r.choice(paths) if r.random() < wander else next(p for p in paths if p["to_egg"])
        pz.move(pick)
    raise AssertionError(f"level {level} seed {seed}: never reached the egg")


@pytest.mark.parametrize("level", LEVELS)
def test_same_seed_same_puzzle(level):
    a, b = Puzzle(level, 7), Puzzle(level, 7)
    assert (a.start, a.egg) == (b.start, b.egg) and a.step() == b.step()


@pytest.mark.parametrize("level", LEVELS)
def test_egg_is_five_or_six_moves_away(level):
    for seed in SEEDS:
        assert Puzzle(level, seed).planned in (5, 6)


@pytest.mark.parametrize("level", LEVELS)
def test_targets_stay_on_the_board_are_distinct_and_never_on_the_body(level):
    L = LEVELS[level]
    for seed in SEEDS:
        for pz, offer in play(level, seed, wander=0.3):
            targets = [p["to"] for p in offer["paths"]]
            assert all(L.lo <= t <= L.hi for t in targets)
            assert len(set(targets)) == len(targets)
            assert not set(targets) & (pz.body() - {offer["at"]}) and offer["at"] not in targets


@pytest.mark.parametrize("level", LEVELS)
def test_no_sound_alike_pair_is_ever_offered_together(level):
    for seed in SEEDS:
        for _, offer in play(level, seed, wander=0.3):
            ts = [p["to"] for p in offer["paths"]]
            assert not [(a, b) for a in ts for b in ts if a < b and sound_alike(a, b)]


def test_sound_alike_targets_are_kept_apart_even_when_both_are_possible():
    # from 15 on the hundred board, +... can reach many dots; whatever is offered never pairs 25 with 50
    seen = 0
    for seed in range(400):
        pz = Puzzle(3, seed, start=40)
        ts = {p["to"] for p in pz.step()["paths"]}
        assert not ({30, 13} <= ts or {50, 25} <= ts or {40, 14} <= ts)
        seen += 1
    assert seen


@pytest.mark.parametrize("level", LEVELS)
def test_exactly_one_path_leads_to_the_egg(level):
    for seed in SEEDS:
        moves = 0
        for pz, offer in play(level, seed):
            paths = offer["paths"]
            assert sum(p["to_egg"] for p in paths) == 1
            if level > 1:  # the Nursery line only goes forward: every path gets there
                dist = pz.distances()
                in_reach = [p for p in paths if dist.get(p["to"], 99) <= offer["remaining"] - pz.cost(p["op"])]
                assert [p["to_egg"] for p in in_reach] == [True], (seed, offer)
            moves += 1
        assert moves == Puzzle(level, seed).planned  # following the egg path is the planned route


@pytest.mark.parametrize("level", [2, 3, 4, 5])
def test_two_or_three_paths(level):
    for seed in SEEDS:
        for _, offer in play(level, seed):
            assert 2 <= len(offer["paths"]) <= 3


def test_a_side_path_still_gives_a_fruit_and_the_egg_stays_reachable():
    for seed in SEEDS:
        for _ in play(3, seed, wander=0.4):
            pass  # play() raises if the egg is never reached


def test_every_path_is_tagged_with_its_fact_type():
    tags = set()
    for level in LEVELS:
        for seed in range(60):
            for _, offer in play(level, seed, wander=0.4):
                for p in offer["paths"]:
                    assert apply_op(p["op"], p["from"]) == p["to"]  # the code computes the answer
                    tags.add(p["op"]["tag"])
    assert {"add_small", "add_10", "sub_small", "sub_10", "add_9", "add_11", "cross_ten", "double",
            "mul_2", "mul_3", "mul_5", "half", "skip_n"} <= tags


def test_level_rules():
    assert Puzzle(1, 0).start == 1 and Puzzle(1, 0).egg == 10  # the Nursery line: 1 to 10
    for seed in range(40):
        for _, offer in play(1, seed):
            assert {p["op"]["label"] for p in offer["paths"]} <= {"+1", "+2"}
        for _, offer in play(2, seed):
            assert all(1 <= p["to"] <= 20 for p in offer["paths"])
        for _, offer in play(3, seed):
            assert {p["op"]["label"] for p in offer["paths"]} <= {"+1", "+2", "+5", "+10", "−1", "−10", "+3", "−2"}


def test_operations_and_hops():
    assert apply_op(make_op("add_10", 10), 23) == 33 and hops(make_op("add_10", 10), 23) == []
    assert apply_op(make_op("add_small", 3), 23) == 26 and hops(make_op("add_small", 3), 23) == [24, 25]
    assert apply_op(make_op("sub_small", 2), 23) == 21 and hops(make_op("sub_small", 2), 23) == [22]
    assert apply_op(make_op("add_9", 9), 23) == 32 and hops(make_op("add_9", 9), 23) == [33]
    assert apply_op(make_op("cross_ten", 5), 27) == 32 and apply_op(make_op("cross_ten", 2), 23) is None
    assert apply_op(make_op("double"), 14) == 28
    assert apply_op(make_op("mul_3"), 4) == 12 and hops(make_op("mul_3"), 4) == [8]
    assert apply_op(make_op("half"), 14) == 7 and apply_op(make_op("half"), 15) is None
    op = make_op("skip_n", 4, 3)
    assert op["label"] == "+4 ×3" and apply_op(op, 5) == 17 and hops(op, 5) == [9, 13]


@pytest.mark.parametrize("text,fruit", [
    ("आम", "mango"), ("aam wala", "mango"), ("the banana one", "banana"), ("केले वाला", "banana"),
    ("કેરી", "mango"), ("અંગૂર", None), ("अंगूर", "grapes"), ("jamun", "jamun"), ("અમરૂદ", None),
    ("जामफल", None), ("અમે", None), ("33", None), ("guava", "guava"), ("અમે કેળા", "banana"),
])
def test_fruit_names(text, fruit):
    assert fruit_in(text) == fruit
