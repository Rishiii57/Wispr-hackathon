"""Bhookha Saanp (the Hungry Snake): boards, operations and seeded puzzles for "Maths with Mynah".

A puzzle is a board of numbered dots, a snake on a start dot, and a golden egg a few moves away.
At each step the snake has 2 or 3 dotted paths to choose from. Each path carries an operation
badge ("+10", "−3", "×3") and a fruit that hides the landing number. The child steers by saying
the landing number of the path they want.

Rules every offer keeps (tests/test_math_puzzles.py checks them):
  - every target is on the board, the targets are distinct, and none is a dot the snake's body
    is on;
  - two targets that sound alike (13/30, सत्रह/सत्तर, પચ્ચીસ/પચાસ, ...) are never offered together;
  - exactly one path keeps the golden egg in reach ("to_egg"); the others are side paths that
    still give a fruit, so every choice is rewarded, but the egg needs the right route;
  - the code computes every answer. The language model never does arithmetic.

How the route works: the egg sits at the end of a seeded random walk of 5-6 moves. At each step a
"budget" of moves remains; the egg path is a move from which the egg can still be reached within
the budget (breadth-first distances over the level's operations), and a side path is one from
which it cannot. Taking a side path re-plans the budget from the new dot, so the child can always
still reach the egg.

Pure and seeded: the same seed gives the same puzzle, live and in tests.
"""
import heapq
import random
from collections import deque
from dataclasses import dataclass

from .normalize import loose, norm
from .numbers import sound_alike

# ---- fruits -----------------------------------------------------------------------------------
FRUITS = ["mango", "banana", "grapes", "guava", "jamun"]
FRUIT_NAMES = {
    "mango": {"hi-IN": "आम", "en-IN": "mango", "gu-IN": "કેરી"},
    "banana": {"hi-IN": "केले", "en-IN": "banana", "gu-IN": "કેળા"},
    "grapes": {"hi-IN": "अंगूर", "en-IN": "grapes", "gu-IN": "દ્રાક્ષ"},
    "guava": {"hi-IN": "अमरूद", "en-IN": "guava", "gu-IN": "જામફળ"},
    "jamun": {"hi-IN": "जामुन", "en-IN": "jamun", "gu-IN": "જાંબુ"},
}
# words a child may use for each fruit, in any language ("aam wala", "the banana one", "કેળાવાળો")
_FRUIT_WORDS = {
    "mango": "आम आमवाला aam aamwala mango mangoes mangos કેરી કેરીવાળો keri",
    "banana": "केला केले केलेवाला केलावाला kela kele kelewala banana bananas કેળું કેળા કેળાવાળો kelu",
    "grapes": "अंगूर अंगूरवाला angoor angur grapes grape દ્રાક્ષ draksh",
    "guava": "अमरूद अमरुद amrood amrud amrut guava guavas જામફળ jamfal jamphal",
    "jamun": "जामुन jamun jamuns જાંબુ જાંબુડા jambu",
}
_FRUIT_KEYS: dict[str, str] = {}
for _f, _ws in _FRUIT_WORDS.items():
    for _w in _ws.split():
        _FRUIT_KEYS[norm(_w)] = _f
        if not _w.isascii():
            _FRUIT_KEYS.setdefault(loose(norm(_w)), _f)


def fruit_in(text: str) -> str | None:
    """The (last) fruit the child named, or None."""
    found = None
    for raw in str(text).replace("-", " ").split():
        n = norm(raw)
        f = _FRUIT_KEYS.get(n) or (_FRUIT_KEYS.get(loose(n)) if n and not n.isascii() else None)
        if f:
            found = f
    return found


# ---- operations -------------------------------------------------------------------------------
TAGS = ["add_small", "add_10", "sub_small", "sub_10", "add_9", "add_11", "cross_ten", "double",
        "mul_2", "mul_3", "mul_5", "half", "skip_n"]


def make_op(tag: str, n: int = 0, times: int = 1) -> dict:
    """An operation: {tag, sym, n, times, label}. label is the badge text on the path."""
    if tag in ("add_small", "add_10", "add_9", "add_11", "cross_ten"):
        return {"tag": tag, "sym": "+", "n": n, "times": 1, "label": f"+{n}"}
    if tag in ("sub_small", "sub_10"):
        return {"tag": tag, "sym": "-", "n": n, "times": 1, "label": f"−{n}"}
    if tag == "double":
        return {"tag": tag, "sym": "x", "n": 2, "times": 1, "label": "×2"}
    if tag.startswith("mul_"):
        k = int(tag[4:])
        return {"tag": tag, "sym": "x", "n": k, "times": 1, "label": f"×{k}"}
    if tag == "half":
        return {"tag": tag, "sym": "/", "n": 2, "times": 1, "label": "÷2"}
    if tag == "skip_n":
        return {"tag": tag, "sym": "+", "n": n, "times": times, "label": f"+{n} ×{times}"}
    raise ValueError(tag)


def apply_op(op: dict, x: int) -> int | None:
    """Where the operation lands from x (None if it does not apply: an odd number halved)."""
    s, n = op["sym"], op["n"]
    if op["tag"] == "cross_ten" and (x % 10 == 0 or x % 10 + n <= 10):
        return None  # "crossing a ten" only when it really crosses one (27 + 5)
    if s == "+":
        return x + n * op["times"]
    if s == "-":
        return x - n
    if s == "x":
        if op["tag"] == "double" and x > 25:
            return None  # "double 14": doubles of small numbers only
        return x * n
    if s == "/":
        return x // n if x % n == 0 else None
    return None


def hops(op: dict, x: int) -> list[int]:
    """The dots MYNAH lights up, one at a time, when she shows the path (help step 3): every dot
    on the way, NOT the landing dot (the child says that one)."""
    t = apply_op(op, x)
    tag, n = op["tag"], op["n"]
    if t is None:
        return []
    if tag in ("add_small", "sub_small", "cross_ten"):
        step = 1 if t > x else -1
        return list(range(x + step, t, step))
    if tag in ("add_10", "sub_10"):
        step = 10 if t > x else -10
        return list(range(x + step, t, step))  # one row at a time
    if tag == "add_9":
        return [x + 10]  # first 10 ahead, then 1 back
    if tag == "add_11":
        return [x + 10]  # first 10 ahead, then 1 more
    if tag == "skip_n":
        return [x + n * k for k in range(1, op["times"])]
    if tag in ("double", "mul_2", "mul_3", "mul_5"):
        return [x * k for k in range(2, n)]  # jumps of x: 4, 8, (12)
    return []


# ---- levels -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Level:
    id: int
    grade: str
    board: str            # "line" | "grid"
    cols: int
    rows: int
    lo: int
    hi: int
    show: str             # which dots show their number: "all" | "tens" (plus the snake's and visited dots)
    ladders: dict         # tag -> notches; each notch is a list of step sizes (skip_n: (n, times))
    moves: tuple = (5, 6)
    paths: tuple = (2, 3)  # how many paths per question (min, max)
    three_share: float = 0.5


LEVELS = {
    1: Level(1, "Nursery-UKG", "line", 10, 1, 1, 10, "all", {"add_small": [[1, 2]]}, (5, 6), (2, 2)),
    2: Level(2, "Class 1", "grid", 5, 4, 1, 20, "all",
             {"add_small": [[1, 2], [2, 3], [3, 4, 5]], "sub_small": [[1], [1, 2], [2, 3]]}, three_share=0.3),
    3: Level(3, "Class 2", "grid", 10, 10, 1, 100, "tens",
             {"add_small": [[1], [1, 2], [2, 5]], "add_10": [[10]], "sub_small": [[1]], "sub_10": [[10]]},
             three_share=0.7),
    4: Level(4, "Class 3", "grid", 10, 10, 1, 100, "tens",
             {"add_9": [[9]], "add_11": [[11]], "cross_ten": [[2, 3, 4], [4, 5, 6], [6, 7, 8]], "double": [[2]],
              "add_10": [[10]], "sub_10": [[10]]}, three_share=0.7),
    5: Level(5, "Classes 4-5", "grid", 10, 10, 1, 100, "tens",
             {"mul_2": [[2]], "mul_3": [[3]], "mul_5": [[5]], "half": [[2]],
              "skip_n": [[(2, 3), (3, 2)], [(3, 3), (4, 3)], [(4, 3), (5, 3), (6, 2)]]}, three_share=0.7),
}
# used only when a level's own operations leave fewer than two paths (never a whole route)
FALLBACK_COST = 6
MAX_DETOUR_FRUITS = 4  # this many fruits beyond the plan, and the egg rolls next to the snake
_FALLBACK = {"add_small": [1, 2, 3], "sub_small": [1, 2], "add_10": [10], "sub_10": [10]}


def _fallback_ops() -> list[dict]:
    return [make_op(tag, n) for tag, ns in _FALLBACK.items() for n in ns]


def level_ops(level: Level, notches: dict | None = None) -> list[dict]:
    """The operations offered at the current notches (adaptivity moves a tag up or down)."""
    ops = []
    for tag, ladder in level.ladders.items():
        k = max(0, min(len(ladder) - 1, (notches or {}).get(tag, 0)))
        for v in ladder[k]:
            ops.append(make_op(tag, *v) if isinstance(v, tuple) else make_op(tag, v))
    return ops


def board(level: Level) -> dict:
    """What the page needs to draw the board."""
    return {"kind": level.board, "cols": level.cols, "rows": level.rows, "lo": level.lo, "hi": level.hi,
            "show": level.show}


# ---- puzzles ----------------------------------------------------------------------------------
class Puzzle:
    """One board from a start dot to the golden egg. step() offers paths, move() takes one."""

    BODY_START = 2  # tail segments before any fruit is eaten

    def __init__(self, level: int, seed: int = 0, notches: dict | None = None, start: int | None = None):
        self.level = LEVELS[level]
        self.rng = random.Random(seed)
        self.notches = dict(notches or {})
        L = self.level
        self.start = start if start is not None else self._pick_start()
        own = self._forward(self.start, self._ops())
        fwd = self._forward(self.start, self._graph_ops())
        # an egg 5-6 moves away, reachable just as fast with the level's own operations
        far = [x for x, d in fwd.items() if d in L.moves and own.get(x) == d] \
            or [x for x, d in own.items() if d in L.moves] \
            or [x for x, d in own.items() if d == max(own.values())]
        if L.board == "line":
            far = [max(far)]  # the egg waits at the end of the line
        weights = [3.0 if x > self.start else 1.0 for x in far]  # mostly forward on the board
        self.egg = self.rng.choices(far, weights)[0]
        self.planned = own[self.egg]
        self.budget = self.planned
        self.visited = [self.start]
        self.eaten = 0
        self.offer: dict | None = None
        self.detours = 0

    # -- geometry
    def on_board(self, x: int | None) -> bool:
        return x is not None and self.level.lo <= x <= self.level.hi

    def cell(self, x: int) -> tuple[int, int]:
        """(row, col) of a dot. The line board is one row."""
        i = x - self.level.lo
        return divmod(i, self.level.cols)

    @property
    def at(self) -> int:
        return self.visited[-1]

    @property
    def done(self) -> bool:
        return self.at == self.egg

    def body(self) -> set[int]:
        """Dots the snake's body is on: the head and as many trail dots as it has segments."""
        return set(self.visited[-(self.BODY_START + self.eaten + 1):])

    # -- planning
    def _pick_start(self) -> int:
        L = self.level
        if L.board == "line":
            return L.lo
        if L.id == 5:
            return self.rng.choice([2, 3, 4, 5, 6, 7, 8])
        if L.id == 2:
            return self.rng.randint(1, 6)
        if L.id == 4:
            return self.rng.randint(11, 40)
        return self.rng.randint(L.lo + 1, 45)  # room to move forward on the hundred board

    def _ops(self) -> list[dict]:
        return level_ops(self.level, self.notches)

    def _fallback(self) -> list[dict]:
        """Plain +/− steps that keep every board connected (never on the Nursery line). They are
        offered only when the level's own operations leave no path from a dot."""
        if self.level.board == "line":
            return []
        own = {(o["tag"], o["n"]) for o in self._ops()}
        return [o for o in _fallback_ops() if (o["tag"], o["n"]) not in own]

    def _graph_ops(self) -> list[dict]:
        return self._ops() + self._fallback()

    def _forward(self, s: int, ops: list[dict]) -> dict[int, int]:
        """Fewest moves from s to every dot."""
        dist, q = {s: 0}, deque([s])
        while q:
            x = q.popleft()
            for op in ops:
                t = apply_op(op, x)
                if self.on_board(t) and t not in dist:
                    dist[t] = dist[x] + 1
                    q.append(t)
        return dist

    def cost(self, op: dict) -> int:
        """A move with the level's own operation costs 1; a fallback step costs much more, so routes
        use it only when nothing else gets there."""
        own = {(o["tag"], o["n"], o["times"]) for o in self._ops()}
        return 1 if (op["tag"], op["n"], op["times"]) in own else FALLBACK_COST

    def distances(self) -> dict[int, int]:
        """Cost of the cheapest route from each dot to the egg (Dijkstra, backwards from the egg)."""
        L = self.level
        back: dict[int, list[tuple[int, int]]] = {}
        for op in self._graph_ops():
            c = self.cost(op)
            for x in range(L.lo, L.hi + 1):
                t = apply_op(op, x)
                if self.on_board(t):
                    back.setdefault(t, []).append((x, c))
        dist = {self.egg: 0}
        heap = [(0, self.egg)]
        while heap:
            d, y = heapq.heappop(heap)
            if d > dist.get(y, 1 << 30):
                continue
            for x, c in back.get(y, []):
                if d + c < dist.get(x, 1 << 30):
                    dist[x] = d + c
                    heapq.heappush(heap, (d + c, x))
        return dist

    def _moves(self, ops: list[dict], cur: int, body: set) -> list:
        out = []
        for op in ops:
            t = apply_op(op, cur)
            if self.on_board(t) and t not in body and all(t != u for _, u in out):
                out.append((op, t))
        return out

    def step(self, prefer: dict | None = None) -> dict:
        """The paths offered from the snake's dot.

        prefer: {"tag": ..., "n": ...} makes the egg path practise that fact (adaptivity) when it can.
        Returns {"at", "egg", "remaining", "paths": [{id, op, from, to, fruit, to_egg, hops, fact}]}."""
        L, cur = self.level, self.at
        dist = self.distances()
        body = self.body()
        own = self._moves(self._ops(), cur, body)
        extra = [m for m in self._moves(self._fallback(), cur, body) if m[1] not in {t for _, t in own}]
        if not own and not extra:  # boxed in by its own body: only the head blocks
            own = self._moves(self._graph_ops(), cur, {cur})
        reach = lambda ms: [m for m in ms if m[1] in dist]  # noqa: E731

        def plan(b):
            ok = lambda m: dist[m[1]] <= b - self.cost(m[0])  # noqa: E731
            good = [m for m in reach(own) if ok(m)] or [m for m in reach(extra) if ok(m)]
            if any(m[1] == self.egg for m in good):
                good = [m for m in good if m[1] == self.egg]
            # side paths: the level's own operations; a fallback step only when there is none
            strict = [m for m in reach(own) if m[1] != self.egg and not ok(m)] \
                or [m for m in reach(extra) if m[1] != self.egg and not ok(m)]
            return good, strict

        b = max(self.budget, dist.get(cur, self.budget))
        good, strict = plan(b)
        if not strict and dist.get(cur, b) < b:  # no side path at this budget: tighten it
            b = dist[cur]
            good, strict = plan(b)
        if not good:  # its own body blocks the cheapest route: the next-cheapest move becomes the route
            cands = reach(own) + reach(extra) or own + extra
            b = min(dist.get(t, 99) + self.cost(op) for op, t in cands)
            good, strict = plan(b)
            good = good or cands[:1]
        self.budget = b
        weights = []
        for op, t in good:
            w = 1.0
            if prefer and op["tag"] == prefer.get("tag"):
                w *= 6.0 if prefer.get("n") in (None, op["n"]) else 3.0
            weights.append(w)
        egg_op, egg_t = self.rng.choices(good, weights)[0]
        rolled = False
        if self.eaten >= self.planned + MAX_DETOUR_FRUITS and egg_t != self.egg:
            # many side paths in a row: the egg rolls to the snake, so a puzzle never drags on
            self.egg, rolled, self.budget = egg_t, True, self.cost(egg_op)
            dist = self.distances()
            strict = [m for m in strict if m[1] != egg_t and m[1] in dist]
        n_paths = L.paths[0] if L.paths[0] == L.paths[1] else (3 if self.rng.random() < L.three_share else 2)
        # side paths: the level's own operations first, the nearest misses first (a detour costs
        # one or two moves, not ten)
        own_ops = {(o["tag"], o["n"]) for o in self._ops()}
        strict.sort(key=lambda m: ((m[0]["tag"], m[0]["n"]) not in own_ops, dist[m[1]], self.rng.random()))
        sides = self._sides(strict, egg_t, n_paths - 1)
        if not sides:  # every move keeps the egg in reach (the Nursery line): any other move
            rest = [m for m in reach(own) + reach(extra) if m[1] != self.egg]
            self.rng.shuffle(rest)
            sides = self._sides(rest, egg_t, n_paths - 1)
        chosen = [(egg_op, egg_t, True)] + [(op, t, False) for op, t in sides]
        self.rng.shuffle(chosen)
        fruits = self.rng.sample(FRUITS, len(chosen))
        paths = []
        for k, ((op, t, to_egg), fruit) in enumerate(zip(chosen, fruits)):
            paths.append({"id": f"p{k}", "op": op, "from": cur, "to": t, "fruit": fruit, "to_egg": to_egg,
                          "hops": hops(op, cur), "fact": fact_text(cur, op)})
        self.offer = {"at": cur, "egg": self.egg, "remaining": self.budget, "paths": paths, "egg_rolled": rolled}
        return self.offer

    def _sides(self, cands: list, egg_t: int, want: int) -> list:
        """Up to `want` side paths (in the order given): distinct targets, none sound-alike with
        another target, one per operation."""
        out, taken = [], {egg_t}
        for op, t in cands:
            if len(out) >= want:
                break
            if t in taken or any(sound_alike(t, u) for u in taken):
                continue
            if any(o["tag"] == op["tag"] and o["n"] == op["n"] for o, _ in out):
                continue
            out.append((op, t))
            taken.add(t)
        return out

    def move(self, path: dict) -> None:
        """The snake takes a path: it eats the fruit and grows one segment."""
        assert self.offer and path["from"] == self.at
        self.visited.append(path["to"])
        self.eaten += 1
        if path["to_egg"]:
            self.budget = max(0, self.budget - self.cost(path["op"]))
        else:  # a side path: plan again from the new dot
            self.detours += 1
            self.budget = self.distances().get(path["to"], self.budget + 1)
        self.offer = None

    def public(self) -> dict:
        return {"level": self.level.id, "board": board(self.level), "start": self.start, "egg": self.egg,
                "at": self.at, "visited": list(self.visited), "planned": self.planned, "eaten": self.eaten,
                "body": self.BODY_START + self.eaten}


def fact_text(x: int, op: dict) -> str:
    """The fact as a parent reads it: "27 + 5", "14 × 2", "4 + 4 + 4 from 8"."""
    if op["tag"] == "skip_n":
        return f"{x} + {op['n']} × {op['times']}"
    sym = {"+": "+", "-": "−", "x": "×", "/": "÷"}[op["sym"]]
    return f"{x} {sym} {op['n']}"
