"""A simulated clock and child for the maths engine (tests and the offline demo check).

MYNAH's audio takes `audio_s` seconds per say; when it ends the engine is told (as the page does),
and the mic opens by itself. A test child says things with say(), taps with tap(), or stays quiet
with wait()."""
from backend.math_engine import MathConfig, MathEngine


class Sim:
    def __init__(self, level=3, lang="hi-IN", seed=1, audio_s=1.5, cfg=None):
        self.audio_s = audio_s
        self.t = 0.0
        self.acts: list[tuple[float, dict]] = []
        self.audio_end = None
        self.e = MathEngine(level, lang, seed, now=0.0, cfg=cfg or MathConfig())
        self._push(self.e.start(0.0))

    # ---- clock
    def _push(self, acts):
        for a in acts or []:
            self.acts.append((round(self.t, 2), a))
            if a["type"] == "say":
                self.audio_end = max(self.audio_end or self.t, self.t) + self.audio_s
            elif a["type"] == "stop_audio":
                self.audio_end = None

    def step(self):
        self.t = round(self.t + 0.1, 2)
        if self.audio_end is not None and self.t >= self.audio_end:
            self.audio_end = None
            self._push(self.e.on_tutor_audio_end(self.t))
        self._push(self.e.tick(self.t))

    def wait(self, secs):
        end = self.t + secs
        while self.t < end - 1e-9:
            self.step()
        return self

    def settle(self, limit=30.0):
        """Run until MYNAH has finished talking and nothing is pending (the mic is open)."""
        end = self.t + limit
        while self.t < end:
            self.step()
            e = self.e
            if self.audio_end is None and not e.pending and e.judge_at is None and not e.awaiting and not e.tutor_busy:
                break
        return self

    # ---- the child
    def say(self, text, dur=0.8, latency_ms=150, settle=True):
        self._push(self.e.on_speech_start(self.t))
        self.wait(dur)
        self._push(self.e.on_transcript(text, self.t, latency_ms, dur * 1000))
        if settle:
            self.settle()
        return self

    def tap(self, path_id):
        self._push(self.e.on_tap(path_id, self.t))
        return self.settle()

    # ---- what happened
    def since(self, k):
        return [a for _, a in self.acts[k:]]

    def mark(self):
        return len(self.acts)

    def kinds(self, k=0):
        return [a["kind"] for a in self.since(k) if a["type"] == "say"]

    def types(self, k=0):
        return [a["type"] for a in self.since(k)]

    def sits(self, k=0):
        """The coach moments said since k (in order)."""
        return [p[1] for a in self.since(k) if a["type"] == "say" for p in a["parts"] if p[0] == "m"]

    @property
    def offer(self):
        return self.e.offer

    def path(self, egg=True):
        return next(p for p in self.e.offer["paths"] if p["to_egg"] == egg)

    def target(self, egg=True):
        return self.path(egg)["to"]

    def not_a_target(self, near=None):
        """A number on no path and not sound-alike with any target."""
        from backend.numbers import sound_alike
        ts = {p["to"] for p in self.e.offer["paths"]}
        base = near if near is not None else min(ts)
        for d in (3, 4, 5, 6, 7, 8, -3, -4, 11, 12):
            n = base + d
            if n > 0 and n not in ts and not any(sound_alike(n, t) for t in ts):
                return n
        raise AssertionError("no free number")
