"""The maths Demo player: a synthetic child (never a real child) that plays Bhookha Saanp by voice.

It answers MYNAH the way a child might, so the whole hands-free loop can be watched with no
microphone and no API keys:

  1. answers a question right;
  2. says "36 नहीं 38" once (a self-correction: the last number wins);
  3. counts aloud once ("24, 25, 26") to show counting on;
  4. says "पता नहीं" ("I don't know") once, then answers after MYNAH shows the path;
  5. answers the rest right until the golden egg hatches, then says "बस" ("enough") for the summary.

The server asks it for the next line each time MYNAH opens the mic (backend/main.py, demo mode);
the page speaks the line with the browser's own voice, pitched up, and the server hears it as text.
"""
from .numbers import sound_alike

SAY = {
    "no": {"hi-IN": "{a} नहीं {b}", "en-IN": "{a}, no, {b}", "gu-IN": "{a} નહીં {b}"},
    "dont_know": {"hi-IN": "पता नहीं", "en-IN": "I don't know", "gu-IN": "ખબર નથી"},
    "bas": {"hi-IN": "बस", "en-IN": "I'm done", "gu-IN": "બસ"},
}


class DemoChild:
    PLAN = ["right", "no", "count", "dont_know"]  # then right answers to the egg

    def __init__(self, lang: str):
        self.lang = lang if lang in SAY["bas"] else "en-IN"
        self.done: list[str] = []
        self.answered_q = None   # the question (by its offer) the child last spoke to
        self.waiting_show = False

    def line(self, e) -> str | None:
        """What the demo child says now that MYNAH has opened the mic, or None (stay quiet)."""
        if e.done:
            return None
        if e.after_goal is not None:
            return SAY["bas"][self.lang] if e.eggs >= 1 else None
        if not e.offer or e.pending or e.paused:
            return None
        offer = e.offer
        egg = next(p for p in offer["paths"] if p["to_egg"])
        if self.waiting_show:  # MYNAH showed the path: now say where it lands
            self.waiting_show = False
            chosen = next((p for p in offer["paths"] if p["id"] == e.q.get("chosen")), egg)
            return str(chosen["to"])
        todo = [s for s in self.PLAN if s not in self.done]
        step = todo[0] if todo else "right"
        if step == "count":
            seq = self._count(offer)
            if seq:
                self.done.append("count")
                return seq
            # no small step on this question: do the next thing now and count on a later question
            step = todo[1] if len(todo) > 1 else "right"
        self.done.append(step)
        if step == "no":
            targets = {p["to"] for p in offer["paths"]}
            wrong = next(n for n in (egg["to"] - 2, egg["to"] + 2, egg["to"] - 3, egg["to"] + 3, egg["to"] + 4)
                         if n > 0 and n not in targets and not any(sound_alike(n, t) for t in targets))
            return SAY["no"][self.lang].format(a=wrong, b=egg["to"])
        if step == "dont_know":
            self.waiting_show = True
            return SAY["dont_know"][self.lang]
        return str(egg["to"])

    @staticmethod
    def _count(offer) -> str | None:
        """Counting aloud to a path's landing number: "32 33 34", "24 25 26 27"."""
        for p in sorted(offer["paths"], key=lambda p: not p["to_egg"]):
            d = p["to"] - p["from"]
            if p["op"]["tag"] in ("add_small", "sub_small", "cross_ten") and 1 <= abs(d) <= 6:
                step = 1 if d > 0 else -1
                seq = list(range(p["from"] + step, p["to"] + step, step))
                while len(seq) < 3:
                    seq.insert(0, seq[0] - step)
                if all(x > 0 for x in seq):
                    return " ".join(map(str, seq))
        return None
