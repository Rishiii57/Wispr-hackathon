"""MYNAH's maths game engine (Bhookha Saanp): a hands-free voice loop around the puzzle boards.

The child steers the snake by saying the landing number of the path they choose. The engine hears
the answer (backend/numbers.py), checks it against the 2-3 numbers on screen, moves the snake, and
keeps the conversation going by itself: question, answer, praise and the next question in the same
breath, nudges when the child is quiet, a help ladder when the answer is not right, and adaptivity.

The same shape as TutorEngine (backend/tutor.py): pure, clock-injected (every method takes `now`),
seeded, and it returns action dicts that backend/main.py turns into messages and audio:

    say           {"type": "say", "kind", "parts"}        MYNAH speaks (parts are math_coach templates)
    board         a new puzzle: board, start, egg, the first paths
    offer         the paths of the next question
    heard_number  {"n", "path_id"}: the bubble shows "33?" for a moment before the snake moves
    move          {"from", "to", "path_id", "grow": True, "fruit", "n", "via"}: the snake eats the fruit
    yawn          a sleepy snake (an answer that is not right: never "wrong", never red)
    show_path     {"path_id", "hops"}: help step 3, the path's dots light up one at a time
    look_around   the snake looks for the child (a long silence)
    tap_offer     the fruits pulse: "or tap a fruit!"
    goal          the egg hatches
    listen        MYNAH has finished: open the mic
    stop_audio    the child talked over MYNAH (barge-in): stop her at once and listen
    pause/resume  auto pause (a long silence, "ruko") and wake ("chalo", or any speech)
    converse      off-script speech for the understanding layer (understand.py, mode "maths")
    summary       the session report

Turn state (self.turn): mynah_speaking -> listening -> judging -> mynah_speaking ...; paused; waking.

The help ladder never says "wrong" and never takes more than 3 tries on one question:
  1st miss: ask again slowly about the path the child seemed to want
  2nd miss: a strategy hint for that kind of fact ("10 ahead means one row down!")
  3rd miss: show it and tell it: the dots light up while MYNAH counts, she says the answer, the snake
            moves, and the fact is kept to practise later.
"I don't know" goes straight to step 3 with the landing number hidden (the child says it); "help" and
"how?" go to step 2; "next" tells the answer and moves on with no penalty.
"""
import random
import statistics
from collections import Counter
from dataclasses import dataclass

from . import math_coach
from .math_coach import HINT_FOR_TAG, MathCoach
from .math_puzzles import FRUIT_NAMES, LEVELS, Puzzle, fact_text, fruit_in
from .normalize import norm
from .numbers import is_counting, numbers_in, sound_alike


@dataclass
class MathConfig:
    confirm_s: float = 0.5          # "33?" shows this long before the snake moves; "no" in time listens again
    counting_wait_s: float = 1.5    # counting aloud ("24, 25...") or an unfinished number: wait for more
    think_s: float = 6.0            # silence before "take your time" (classes 2-5)
    young_think_s: float = 8.0      # the same at levels 1 and 2
    think_max_s: float = 10.0       # a slow thinker's nudge never comes later than this
    hint_s: float = 12.0            # silence before the strategy hint (ladder step 2)
    there_s: float = 25.0           # "are you there?"
    auto_pause_s: float = 45.0      # MYNAH sits and waits for "chalo"
    next_board_s: float = 2.5       # after the egg: start the next board unless the child says no
    fluent_s: float = 4.0           # right on the first try within this many seconds: fluent
    max_tries: int = 3              # never more than this many tries on one question
    unheard_tap: int = 2            # unheard answers in a row before "or tap a fruit!"
    speaking_max_s: float = 10.0    # safety expiry for a speech start with no transcript
    vad_silence_ms: int = 300
    practise_share: float = 0.25    # about 1 question in 4 practises a fact (practise-later or a strong tag)
    level_up_eggs: int = 3          # eggs at this level...
    level_up_fluent: float = 0.8    # ...with this share of fluent answers: offer the next level
    barge_in: bool = True           # the child may talk over MYNAH; she stops and listens


# spoken commands, in any of the three languages (keyword rules: instant, no model needed)
COMMANDS = {
    "stop": ["bas", "stop", "i'm done", "im done", "i am done", "enough", "बस", "बस करो", "ख़त्म", "खत्म", "બસ", "પૂરું"],
    "pause": ["ruko", "wait", "pause", "tired", "रुको", "रुक जाओ", "थक", "ठहरो", "રોકો", "થોભો", "થાકી", "થાક્યો"],
    "resume": ["chalo", "let's go", "lets go", "continue", "go on", "चलो", "चलिए", "चल", "ચાલો", "ચાલ"],
    "again": ["phir se", "fir se", "again", "repeat", "once more", "दोबारा", "फिर से", "फिरसे", "एक बार और", "ફરીથી",
              "ફરી થી", "ફરી બોલ"],
    "easy": ["aasan", "asan", "easy", "easier", "आसान", "सरल", "સહેલું", "સરળ"],
    "harder": ["mushkil wala", "harder", "difficult one", "मुश्किल वाला", "कठिन वाला", "बड़ा वाला", "અઘરું", "મુશ્કેલ"],
    "dont_know": ["pata nahi", "pata nahin", "don't know", "dont know", "do not know", "no idea", "पता नहीं", "नहीं पता",
                  "नहीं आता", "मालूम नहीं", "ખબર નથી", "નથી ખબર", "નથી આવડતું"],
    "help": ["madad", "help", "मदद", "help me", "મદદ"],
    "how": ["kaise", "how", "कैसे", "કેવી રીતે", "કઈ રીતે"],
    "next": ["aage", "next", "skip", "आगे", "अगला", "छोड़ो", "આગળ", "છોડ"],
}
YES = ["haan", "han", "ha", "yes", "yeah", "ok", "okay", "sure", "chalo", "हाँ", "हां", "हा", "जी", "ठीक", "चलो", "હા", "હાં",
       "ચાલો", "બરાબર"]
NO = ["nahi", "nahin", "no", "nope", "not", "नहीं", "नही", "ना", "न", "ના", "નહીં", "નહિ"]


def _has(text: str, words: list[str]) -> bool:
    t = " " + " ".join(norm(w) for w in text.replace("?", " ").replace("!", " ").split()) + " "
    for w in words:
        k = " ".join(norm(x) for x in w.split())
        if f" {k} " in t:
            return True
    return False


def command_in(text: str) -> str | None:
    """A voice command, or None. Checked only when the child said no number."""
    for cmd in ("dont_know", "stop", "pause", "resume", "again", "easy", "harder", "help", "how", "next"):
        if _has(text, COMMANDS[cmd]):
            return cmd
    return None


class MathEngine:
    def __init__(self, level: int = 3, lang: str = "hi-IN", seed: int = 0, now: float = 0.0,
                 cfg: MathConfig | None = None):
        self.level = level if level in LEVELS else 3
        self.lang = lang
        self.cfg = cfg or MathConfig()
        self.seed = seed
        self.rng = random.Random(seed)
        self.coach = MathCoach(lang, seed)
        self.notches: dict[str, int] = {}
        self.puzzle: Puzzle | None = None
        self.offer: dict | None = None
        self.boards = 0
        self.turn = "idle"
        self.done = self.paused = self.speaking = self.tutor_busy = False
        self.speech_started_at = 0.0
        self.tutor_busy_since = 0.0
        self.started_at = now
        self.last_activity = now
        self.log: list[dict] = []
        self.q: dict = {}
        self.buffer: list[str] = []
        self.buffer_end = 0.0
        self.judge_at: float | None = None
        self.pending: dict | None = None      # a heard right answer, shown as "33?" before the move
        self.after_goal: dict | None = None   # waiting a moment for "no" before the next board
        self.offer_level = False              # asked "shall we go to the big board?"
        self.unheard = 0                      # unheard answers in a row (tap offer after 2)
        self.awaiting = False                 # waiting for the understanding layer
        self.awaiting_since = 0.0
        self.recent_replies: list[str] = []
        self.answers: list[dict] = []         # one per question answered
        self.eggs = 0
        self.egg_results: list[dict] = []     # per egg: level, fluent share, help
        self.fruits = 0
        self.helps = 0
        self.unsure: list[dict] = []          # "Mynah wasn't sure": sound-alike re-checks, unheard answers
        self.practise: list[dict] = []        # facts to practise later
        self.counting_on = 0
        self.commands: list[str] = []
        self.think_times: list[float] = []    # this child's own thinking time (adaptive nudges)
        self.streak_fluent: Counter = Counter()
        self.streak_helped: Counter = Counter()
        self.lead: list = []                  # a line to say before the next question ("an easy one!")
        self.level_changes: list[int] = []

    # =========================================================================================
    # inputs
    # =========================================================================================
    def start(self, now: float) -> list[dict]:
        """Hello, the first board and the first question, all in one breath."""
        self.last_activity = now
        self._log(now, "start", level=self.level, lang=self.lang)
        return self._new_board(now, [self.coach.part("start")])

    def restart_clock(self, now: float) -> None:
        self.last_activity = now

    def pause(self, now: float) -> list[dict]:
        """Paused by a grown-up (the orb) or by voice. The mic stays in wake mode."""
        self.paused = True
        self.turn = "paused"
        self.judge_at, self.pending, self.buffer = None, None, []
        self._log(now, "pause")
        return []

    def resume(self, now: float, lead: list | None = None) -> list[dict]:
        """Back from a pause: MYNAH asks the question again."""
        if not self.paused:
            return []
        self.paused = False
        self.speaking = False
        self.last_activity = now
        self._reset_silence(now)
        self._log(now, "resume")
        acts = [{"type": "resume"}]
        if self.after_goal is not None or self.offer is None:
            return acts + self._next_board(now, lead or [self.coach.part("welcome_back")])
        return acts + [self._say(now, "ask", (lead or [self.coach.part("welcome_back")]) + self._ask_parts())]

    def on_speech_start(self, now: float) -> list[dict]:
        self.speaking = True
        self.speech_started_at = now
        self.judge_at = None  # more is coming: judge when this utterance is over
        if self.q and self.q.get("first_speech") is None and not self.tutor_busy:
            self.q["first_speech"] = now
        if self.paused:
            self.turn = "waking"
            return []
        if self.tutor_busy and self.cfg.barge_in:
            # the child talks over MYNAH: she stops within a moment and listens
            self.tutor_busy = False
            self.turn = "listening"
            self._log(now, "barge_in")
            if self.q and self.q.get("first_speech") is None:
                self.q["first_speech"] = now
            return [{"type": "stop_audio"}]
        self.turn = "listening"
        return []

    def on_speech_end(self, now: float) -> None:
        """The page's voice detector heard the child stop (used for timing only)."""
        self.speaking = False

    def on_partial(self, text: str, now: float) -> None:
        self.speaking = True
        self.speech_started_at = now

    def on_transcript(self, text: str, now: float, latency_ms: float = 0.0,
                      duration_ms: float | None = None) -> list[dict]:
        self.speaking = False
        speech_end = now - latency_ms / 1000.0 - self.cfg.vad_silence_ms / 1000.0
        self.last_activity = max(self.last_activity, speech_end)
        self._log(now, "transcript", text=text)
        if self.done or not text or not text.strip():
            return []
        if self.q:
            self.q["silence_since"] = now
            self.q["nudges"] = 0
            if self.q.get("first_speech") is None:
                self.q["first_speech"] = speech_end - (duration_ms or 0) / 1000.0
        self.buffer.append(text.strip())
        self.buffer_end = speech_end
        if self.paused:  # ANY speech wakes the game ("chalo", "Mynah", or just an answer)
            return self._wake(now)
        nums = numbers_in(" ".join(self.buffer), self.lang)
        targets = self._targets()
        counting = len(nums) >= 2 and abs(nums[-1] - nums[-2]) == 1
        tens_open = bool(nums) and nums[-1] in (20, 30, 40, 50, 60, 70, 80, 90) and nums[-1] not in targets \
            and any(nums[-1] < t < nums[-1] + 10 for t in targets)
        unfinished = counting or tens_open
        if unfinished and self.offer and not self.pending:
            # counting aloud ("24, 25, 26") or a tens word that may go on ("thirty..."): wait for the rest
            self.judge_at = speech_end + self.cfg.counting_wait_s
            self.turn = "judging"
            return []
        return self._judge(now)

    def on_tutor_audio_start(self, now: float) -> None:
        self.tutor_busy = True
        self.tutor_busy_since = now
        self.turn = "mynah_speaking"

    def on_tutor_audio_end(self, now: float) -> list[dict]:
        """MYNAH has finished speaking: the mic opens by itself (no button)."""
        self.tutor_busy = False
        self.last_activity = max(self.last_activity, now)
        if self.q and not self.q.get("asked_at_end"):
            self.q["asked_at_end"] = now
        if self.q and (self.q.get("restart_silence") or self.q.get("silence_since") is None):
            self.q["silence_since"] = now  # the quiet time starts when MYNAH stops (nudges don't restart it)
        if self.after_goal is not None:
            self.after_goal["since"] = now
        if self.done:
            return []
        if self.paused:
            self.turn = "paused"
            return [{"type": "listen", "wake": True}]  # low-power wake listening
        self.turn = "listening"
        return [{"type": "listen"}]

    def on_tap(self, path_id: str, now: float) -> list[dict]:
        """A fruit tapped (the optional fallback): it picks that path. At level 1 it is the answer."""
        p = self._path(path_id)
        if not p or self.done or self.pending:
            return []
        self.unheard = 0
        if self.paused:
            self.paused = False
            self.turn = "listening"
        self._log(now, "tap", path=path_id)
        if self.level == 1:
            self.q["tapped"] = True
            return self._commit(now, p, p["to"], how="tap")
        self.q["chosen"] = p["id"]
        return [self._say(now, "ask_one", [self.coach.part("ask_one_path", **self._slots(p))], path_id=p["id"])]

    def tick(self, now: float) -> list[dict]:
        if self.done or self.turn == "idle":
            return []
        cfg = self.cfg
        if self.pending and now >= self.pending["at"]:
            p, n, how = self.pending["path"], self.pending["n"], self.pending["how"]
            self.pending = None
            return self._commit(now, p, n, how=how)
        if self.paused:
            return []
        if self.tutor_busy:
            if now - self.tutor_busy_since <= 25:
                return []
            self.on_tutor_audio_end(now)  # the page never said the audio ended
        if self.judge_at is not None and now >= self.judge_at and not self.speaking:
            return self._judge(now)
        if self.speaking:
            if now - self.speech_started_at <= cfg.speaking_max_s:
                return []
            self.speaking = False
        if self.awaiting:
            if now - self.awaiting_since < 4.0:
                return []
            self.awaiting = False  # the understanding layer never answered: ask again
            return self._unheard(now)
        if self.after_goal is not None:
            since = self.after_goal.get("since")
            wait = cfg.next_board_s * (3 if self.offer_level else 1)
            if since is not None and now - since >= wait:
                lead = []
                if self.offer_level:  # no answer to "shall we go to the big board?": stay, play on
                    self.offer_level = False
                return self._next_board(now, lead)
            return []
        if not self.q or self.pending or self.judge_at is not None:
            return []
        return self._silence(now)

    # =========================================================================================
    # judging what the child said
    # =========================================================================================
    def _judge(self, now: float) -> list[dict]:
        text = " ".join(self.buffer)
        self.buffer = []
        self.judge_at = None
        self.turn = "judging"
        nums = numbers_in(text, self.lang)
        if self.pending:  # "33?" is on screen: "no" means listen again; another number replaces it
            if not nums and _has(text, NO):
                self.pending = None
                self._log(now, "confirm_no")
                return [{"type": "heard_number", "n": None},
                        self._say(now, "confirm_no", [self.coach.part("confirm_no")])]
            if not nums:
                return []
            self.pending = None
        if self.after_goal is not None:
            return self._after_goal_reply(text, now)
        if not self.offer:
            return []
        targets = self._targets()
        if nums and nums[-1] in targets:
            return self._right(now, targets[nums[-1]], nums[-1], counting=len(nums) >= 3 and is_counting(nums))
        if nums:
            return self._not_target(now, nums[-1], text)
        cmd = command_in(text)
        if cmd:
            return self._command(cmd, now)
        fruit = fruit_in(text)
        if fruit and any(p["fruit"] == fruit for p in self.offer["paths"]):
            return self._pick_fruit(fruit, now)
        return self._converse(text, now)

    def _right(self, now: float, path: dict, n: int, counting: bool = False) -> list[dict]:
        """Heard a target: show "33?" for a moment, then the snake moves (unless the child says no)."""
        self.unheard = 0
        self.pending = {"path": path, "n": n, "at": now + self.cfg.confirm_s, "how": "counting" if counting else "voice"}
        self._log(now, "heard", n=n, path=path["id"], counting=counting)
        return [{"type": "heard_number", "n": n, "path_id": path["id"]}]

    def _not_target(self, now: float, n: int, text: str) -> list[dict]:
        """A number that is not on any path. Sounds like one? Ask once more (not a mistake)."""
        self.unheard = 0
        alike = [p for p in self.offer["paths"] if sound_alike(n, p["to"])]
        if alike and not self.q.get("rechecked"):
            self.q["rechecked"] = True
            self.unsure.append({"fact": alike[0]["fact"], "heard": text, "n": n, "target": alike[0]["to"]})
            self._log(now, "recheck", n=n)
            return [self._say(now, "did_you_say", [self.coach.part("did_you_say")])]
        return self._miss(now, n)

    def _miss(self, now: float, n: int | None) -> list[dict]:
        """An answer that is not right: a sleepy yawn, and the next rung of the help ladder."""
        q = self.q
        q["tries"] += 1
        q["helped"] = True
        wanted = self._wanted(n)
        q["chosen"] = wanted["id"]
        self._log(now, "miss", n=n, tries=q["tries"], path=wanted["id"])
        acts: list[dict] = [{"type": "yawn"}]
        near = n is not None and abs(n - wanted["to"]) <= 2
        lead = [self.coach.part("close_miss" if near else "not_yet")]
        if q["tries"] >= self.cfg.max_tries:  # third try: show it, tell it, carry on
            return acts + self._tell(now, wanted, lead=lead, practise=True)
        if q["tries"] == 1:
            self.helps += 1  # step 1: again, slowly, about the path the child seemed to want
            q["rung"] = max(q["rung"], 1)
            return acts + [self._say(now, "retry", lead + [self.coach.part("retry_slow", **self._slots(wanted))],
                                     path_id=wanted["id"], slow=True)]
        return acts + self._hint(now, wanted, lead)  # step 2

    def _wanted(self, n: int | None) -> dict:
        """The path the child seemed to want: the one they named or tapped, or the nearest number."""
        if self.q.get("chosen"):
            return self._path(self.q["chosen"])
        paths = self.offer["paths"]
        if n is None:
            return next(p for p in paths if p["to_egg"])
        return min(paths, key=lambda p: (abs(p["to"] - n), not p["to_egg"]))

    def _hint(self, now: float, path: dict, lead: list | None = None, nudge: bool = False) -> list[dict]:
        """Help step 2: a strategy hint matched to the kind of fact, then the question for that path."""
        self.helps += 1
        self.q["rung"] = max(self.q["rung"], 2)
        self.q["helped"] = True
        self.q["hinted"] = True
        sit = HINT_FOR_TAG.get(path["op"]["tag"], "hint_add_small")
        parts = (lead or []) + [self.coach.part(sit, **self._slots(path)),
                                self.coach.part("ask_one_path", **self._slots(path))]
        self._log(now, "hint", tag=path["op"]["tag"])
        return [self._say(now, "hint", parts, path_id=path["id"], keep_silence=nudge)]

    def _show(self, now: float, path: dict, lead: list | None = None) -> list[dict]:
        """Help step 3: the path's dots light up one hop at a time while MYNAH counts along; the
        landing number stays hidden, and the child says it."""
        self.q["rung"] = max(self.q["rung"], 3)
        self.q["helped"] = True
        self.q["chosen"] = path["id"]
        self.helps += 1
        hop_parts = [("m", "count_hop", 0, {"n": h}) for h in path["hops"]]
        parts = (lead or []) + [self.coach.part("show_intro", **self._slots(path))] + hop_parts \
            + [self.coach.part("show_tail")]
        self._log(now, "show", path=path["id"])
        return [{"type": "show_path", "path_id": path["id"], "hops": path["hops"]},
                self._say(now, "show", parts, path_id=path["id"])]

    def _tell(self, now: float, path: dict, lead: list | None = None, practise: bool = True,
              skip: bool = False) -> list[dict]:
        """Help step 4: MYNAH says the answer, the snake moves there, the puzzle goes on."""
        self.q["told"] = True
        self.q["helped"] = not skip or self.q.get("helped", False)
        if practise and not skip:
            self._practise_later(path)
        if not skip:
            self.helps += 1
        sit = "skip_tell" if skip else "tell"
        tell = [self.coach.part(sit, **{**self._slots(path), "n": path["to"]})]
        acts = [] if skip else [{"type": "show_path", "path_id": path["id"], "hops": path["hops"], "reveal": True}]
        return acts + self._commit(now, path, path["to"], how="told", lead=(lead or []) + tell)

    def _pick_fruit(self, fruit: str, now: float, lead: list | None = None) -> list[dict]:
        """"आम!" The child chose a path by its fruit: where does it land?"""
        p = next(p for p in self.offer["paths"] if p["fruit"] == fruit)
        self.q["chosen"] = p["id"]
        self.unheard = 0
        self._log(now, "pick_fruit", fruit=fruit)
        return [self._say(now, "ask_one", (lead or []) + [self.coach.part("ask_one_path", **self._slots(p))],
                          path_id=p["id"])]

    # ---- the move -------------------------------------------------------------------------------
    def _commit(self, now: float, path: dict, n: int, how: str = "voice", lead: list | None = None) -> list[dict]:
        """The snake slides along the path, eats the fruit and grows; MYNAH praises and, in the same
        breath, asks the next question (or the egg hatches)."""
        q = self.q
        fluent = self._record(now, path, how)
        self.puzzle.move(path)
        self.fruits += 1
        self.q = {}
        via = [h for h in path["hops"]] if path["op"]["tag"] in ("add_small", "sub_small", "add_10", "sub_10") else []
        acts: list[dict] = [{"type": "move", "from": path["from"], "to": path["to"], "path_id": path["id"], "grow": True,
                             "fruit": path["fruit"], "n": n, "via": via, "how": how}]
        parts = list(lead or [])
        if self.level == 1 and how != "told":  # the Nursery line: MYNAH counts each hop aloud
            parts += [("m", "count_hop", 0, {"n": h}) for h in path["hops"] + [path["to"]]]
        if how != "told":
            if how == "counting":
                self.counting_on += 1
                parts.append(self.coach.part("counting_on_praise"))
            elif q.get("hinted") or q.get("rung", 0) >= 2:
                parts.append(self.coach.part("strategy_praise"))
            parts.append(self.coach.part("right", n=n))
        notch = self._adapt(path, fluent, q)
        if notch < 0:  # "चलो, एक आसान वाला!" before the next question (on this board or the next)
            self.lead.append(self.coach.part("easier"))
        if self.puzzle.done:
            return acts + self._goal(now, parts)
        parts += self.lead
        self.lead = []
        offer = self._next_offer()
        acts.append({"type": "offer", **self._offer_public(offer)})
        return acts + [self._say(now, "right" if how != "told" else "tell", parts + self._ask_parts(), next_q=True)]

    def _goal(self, now: float, parts: list) -> list[dict]:
        """The golden egg hatches. Specific praise, then the next board (or the next level)."""
        self.eggs += 1
        board_answers = [a for a in self.answers if a["board"] == self.boards]
        alone = sum(1 for a in board_answers if a["first_try"])
        k = len(board_answers)
        fluent_share = sum(1 for a in board_answers if a["fluent"]) / max(1, k)
        self.egg_results.append({"level": self.level, "fruits": k, "alone": alone, "fluent": round(fluent_share, 2)})
        self._log(now, "goal", eggs=self.eggs, fruits=k, alone=alone)
        sit = "goal_alone" if alone == k else "goal"
        parts = parts + [self.coach.part(sit, k=alone if sit == "goal_alone" else k)]
        same = [e for e in self.egg_results if e["level"] == self.level][-self.cfg.level_up_eggs:]
        if (self.level < 5 and len(same) >= self.cfg.level_up_eggs
                and all(e["fluent"] >= self.cfg.level_up_fluent for e in same) and not self.offer_level):
            self.offer_level = True
            parts.append(self.coach.part("level_up"))
        else:
            parts.append(self.coach.part("one_more"))
        self.after_goal = {"since": None}
        self.offer = None
        return [{"type": "goal", "eggs": self.eggs, "fruits": k, "alone": alone, "level": self.level},
                self._say(now, "goal", parts)]

    def _after_goal_reply(self, text: str, now: float) -> list[dict]:
        """After the egg: "no" / "bas" ends the session; "yes" to the big board moves up a level."""
        if command_in(text) == "stop" or (not self.offer_level and _has(text, NO)):
            return self._goodbye(now)
        if self.offer_level:
            self.offer_level = False
            if _has(text, YES) and not _has(text, NO):
                self.level = min(5, self.level + 1)
                self.level_changes.append(self.level)
                self._log(now, "level_up", level=self.level)
                return [{"type": "level", "level": self.level}] + self._next_board(now, [])
        return self._next_board(now, [])

    def _next_board(self, now: float, lead: list) -> list[dict]:
        self.after_goal = None
        lead, self.lead = lead + self.lead, []
        return self._new_board(now, lead)

    def _new_board(self, now: float, lead: list) -> list[dict]:
        self.puzzle = Puzzle(self.level, seed=self.rng.randrange(1 << 30), notches=self.notches)
        self.boards += 1
        offer = self._next_offer()
        self._log(now, "board", level=self.level, start=self.puzzle.start, egg=self.puzzle.egg)
        return [{"type": "board", **self.puzzle.public(), "offer": self._offer_public(offer)},
                self._say(now, "ask", lead + self._ask_parts(), next_q=True)]

    def _next_offer(self) -> dict:
        """The next question. About 1 in 4 practises a fact: one to practise later, or a strong tag."""
        prefer = None
        if self.rng.random() < self.cfg.practise_share:
            ours = [f for f in self.practise if f["tag"] in LEVELS[self.level].ladders]
            if ours:
                f = self.rng.choice(ours)
                prefer = {"tag": f["tag"], "n": f["n"]}
            else:
                strong = self._strong_tags()
                if strong:
                    prefer = {"tag": self.rng.choice(strong)}
        self.puzzle.notches = dict(self.notches)
        self.offer = self.puzzle.step(prefer)
        self.q = {"tries": 0, "rung": 0, "chosen": None, "rechecked": False, "helped": False, "told": False,
                  "asked_at": None, "asked_at_end": None, "first_speech": None, "silence_since": None, "nudges": 0,
                  "board": self.boards}
        return self.offer

    # ---- adaptivity -------------------------------------------------------------------------------
    def _record(self, now: float, path: dict, how: str) -> bool:
        q = self.q
        start = q.get("asked_at_end") or now
        speech = q.get("first_speech")
        think = max(0.0, (speech if speech is not None else now) - start)
        first_try = q["tries"] == 0 and not q.get("helped") and how in ("voice", "counting", "tap")
        fluent = first_try and think <= self.cfg.fluent_s
        if first_try:
            self.think_times = (self.think_times + [think])[-8:]
        self.answers.append({"fact": path["fact"], "tag": path["op"]["tag"], "n": path["op"]["n"], "to": path["to"],
                             "first_try": first_try, "fluent": fluent, "think_s": round(think, 2),
                             "tries": q["tries"], "rung": q["rung"], "how": how, "board": self.boards,
                             "level": self.level})
        self._log(now, "answer", fact=path["fact"], first_try=first_try, fluent=fluent, think=round(think, 2))
        return fluent

    def _adapt(self, path: dict, fluent: bool, q: dict) -> int:
        """3 fluent answers in a row on a tag: a bigger step. 2 helped in a row: a smaller one."""
        tag = path["op"]["tag"]
        ladder = LEVELS[self.level].ladders.get(tag)
        if not ladder:
            return 0
        helped = q.get("helped") or q.get("told")
        if fluent:
            self.streak_fluent[tag] += 1
            self.streak_helped[tag] = 0
        elif helped:
            self.streak_helped[tag] += 1
            self.streak_fluent[tag] = 0
        else:
            self.streak_fluent[tag] = 0
        cur = self.notches.get(tag, 0)
        if self.streak_fluent[tag] >= 3 and cur < len(ladder) - 1:
            self.notches[tag] = cur + 1
            self.streak_fluent[tag] = 0
            self._log(0, "notch", tag=tag, notch=cur + 1)
            return 1
        if self.streak_helped[tag] >= 2 and cur > 0:
            self.notches[tag] = cur - 1
            self.streak_helped[tag] = 0
            self._log(0, "notch", tag=tag, notch=cur - 1)
            return -1
        return 0

    def _step_all(self, d: int) -> bool:
        changed = False
        for tag, ladder in LEVELS[self.level].ladders.items():
            cur = self.notches.get(tag, 0)
            new = max(0, min(len(ladder) - 1, cur + d))
            if new != cur:
                self.notches[tag] = new
                changed = True
        return changed

    def _strong_tags(self) -> list[str]:
        by = Counter(a["tag"] for a in self.answers if a["fluent"])
        tot = Counter(a["tag"] for a in self.answers)
        return [t for t in by if by[t] >= 2 and by[t] / tot[t] >= 0.75 and t in LEVELS[self.level].ladders]

    def _practise_later(self, path: dict) -> None:
        if not any(f["fact"] == path["fact"] for f in self.practise):
            self.practise.append({"fact": path["fact"], "tag": path["op"]["tag"], "n": path["op"]["n"],
                                  "from": path["from"], "to": path["to"], "op": path["op"]})

    # ---- silence ------------------------------------------------------------------------------------
    def think_limit(self) -> float:
        """How long to wait before "take your time": per level, then this child's own thinking time."""
        base = self.cfg.young_think_s if self.level <= 2 else self.cfg.think_s
        if len(self.think_times) < 3:
            return base
        med = statistics.median(self.think_times)
        return min(self.cfg.think_max_s, max(base, 1.5 * med))

    def _reset_silence(self, now: float) -> None:
        if self.q:
            self.q["silence_since"] = now
            self.q["nudges"] = 0

    def _silence(self, now: float) -> list[dict]:
        q = self.q
        since = q.get("silence_since")
        if since is None:
            return []
        quiet = now - since
        stage = q["nudges"]
        cfg = self.cfg
        if stage == 0 and quiet >= self.think_limit():
            q["nudges"] = 1
            return [self._say(now, "think", [self.coach.part("think")], keep_silence=True)]
        if stage == 1 and quiet >= cfg.hint_s:
            q["nudges"] = 2
            return self._hint(now, self._wanted(None), nudge=True)
        if stage == 2 and quiet >= cfg.there_s:
            q["nudges"] = 3
            return [{"type": "look_around"},
                    self._say(now, "are_you_there", [self.coach.part("are_you_there")], keep_silence=True)]
        if stage == 3 and quiet >= cfg.auto_pause_s:
            q["nudges"] = 4
            self._log(now, "auto_pause")
            self.pause(now)
            return [{"type": "pause", "auto": True}, self._say(now, "sit_waiting", [self.coach.part("sit_waiting")])]
        return []

    def _wake(self, now: float) -> list[dict]:
        """Paused: any speech wakes the game. "bas" ends it; an answer is judged straight away."""
        text = " ".join(self.buffer)
        nums = numbers_in(text, self.lang)
        if not nums and command_in(text) == "stop":
            self.buffer = []
            return self._goodbye(now)
        self.paused = False
        self.turn = "listening"
        self._reset_silence(now)
        self._log(now, "wake", text=text)
        if self.offer and nums:  # the answer itself woke MYNAH up
            return [{"type": "resume"}] + self._judge(now)
        self.buffer = []
        acts = [{"type": "resume"}]
        if self.after_goal is not None or self.offer is None:
            return acts + self._next_board(now, [self.coach.part("welcome_back")])
        return acts + [self._say(now, "ask", [self.coach.part("welcome_back")] + self._ask_parts())]

    # ---- commands and the understanding layer --------------------------------------------------------
    def _command(self, cmd: str, now: float, lead: list | None = None) -> list[dict]:
        self.commands.append(cmd)
        self._log(now, "command", cmd=cmd)
        lead = lead or []
        if cmd == "stop":
            return self._goodbye(now, lead)
        if cmd == "pause":
            self.pause(now)
            return [{"type": "pause"}, self._say(now, "break", lead + [self.coach.part("take_break")])]
        if cmd == "resume":  # "chalo" while playing: just carry on
            return [self._say(now, "ask", lead + [self.coach.part("sure")] + self._ask_parts())]
        if cmd == "again":
            return [self._say(now, "ask", lead + [self.coach.part("sure")] + self._ask_parts())]
        if cmd in ("help", "how"):
            return self._hint(now, self._wanted(None), lead)
        if cmd == "dont_know":
            return self._show(now, self._wanted(None), lead + [self.coach.part("comfort")])
        if cmd == "next":
            return self._tell(now, self._wanted(None), lead, practise=False, skip=True)
        if cmd in ("easy", "harder"):
            d = -1 if cmd == "easy" else 1
            self._step_all(d)
            self.puzzle.notches = dict(self.notches)
            offer = self._next_offer()
            sit = "easier" if cmd == "easy" else "harder"
            return [{"type": "offer", **self._offer_public(offer)},
                    self._say(now, "ask", lead + [self.coach.part(sit)] + self._ask_parts(), next_q=True)]
        return []

    def _converse(self, heard: str, now: float) -> list[dict]:
        if self.awaiting:
            return []
        self.awaiting = True
        self.awaiting_since = now
        self.turn = "judging"
        ctx = {"language": self.lang, "level": self.level, "question": self._ask_text(),
               "paths": [{"fruit": p["fruit"], "op": p["op"]["label"]} for p in self.offer["paths"]],
               "tries_on_question": self.q.get("tries", 0), "recent_replies": self.recent_replies[-3:]}
        self._log(now, "converse", heard=heard)
        return [{"type": "converse", "heard": heard, "context": ctx}]

    def respond(self, res: dict | None, heard: str, now: float) -> list[dict]:
        """Act on what the understanding layer made of off-script speech."""
        self.awaiting = False
        if self.done or self.paused or not self.offer:
            return []
        if not res or res.get("intent") == "answer_attempt":
            return self._unheard(now, heard)
        intent, strategy = res["intent"], res.get("strategy")
        self._log(now, "understood", intent=intent, strategy=strategy, source=res.get("source"))
        self.unheard = 0
        reply = (res.get("reply") or "").strip()
        if reply and reply not in self.recent_replies and not any(ch.isdigit() for ch in reply):
            lead = [("text", reply)]
            self.recent_replies = (self.recent_replies + [reply])[-5:]
        else:
            lead = [self.coach.part({"frustrated": "comfort", "dont_know": "comfort", "want_break": "take_break",
                                     "repeat_request": "sure", "chatter": "back_to_question"}.get(intent, "sure"))]
            if intent == "want_break":
                lead = []
        if intent == "pick_fruit" or strategy == "ask_path_number":
            fruit = res.get("fruit") or fruit_in(heard)
            fruit = fruit if fruit in FRUIT_NAMES else fruit_in(str(fruit or ""))
            if fruit and any(p["fruit"] == fruit for p in self.offer["paths"]):
                return self._pick_fruit(fruit, now, lead if lead and lead[0][0] == "text" else None)
        if intent == "want_break" or strategy == "break":
            return self._command("pause", now, lead)
        if intent == "dont_know" or strategy == "show_path":
            return self._show(now, self._wanted(None), lead)
        if intent == "how" or strategy == "hint":
            return self._hint(now, self._wanted(None), lead)
        if intent == "skip" or strategy == "tell_and_move":
            return self._tell(now, self._wanted(None), lead, practise=False, skip=True)
        if intent == "frustrated":
            if self._step_all(-1):
                lead = lead + [self.coach.part("easier")]
                offer = self._next_offer()
                return [{"type": "offer", **self._offer_public(offer)},
                        self._say(now, "ask", lead + self._ask_parts(), next_q=True)]
            return self._show(now, self._wanted(None), lead)
        # repeat_request, chatter, encourage: a warm line, then back to the question
        return [self._say(now, "ask", lead + self._ask_parts())]

    def _unheard(self, now: float, heard: str = "") -> list[dict]:
        self.unheard += 1
        if heard:
            self.unsure.append({"fact": None, "heard": heard, "n": None, "target": None})
        if self.unheard >= self.cfg.unheard_tap:
            self.unheard = 0
            return [{"type": "tap_offer"}, self._say(now, "tap_offer", [self.coach.part("tap_offer")])]
        return [self._say(now, "did_not_hear", [self.coach.part("did_not_hear")])]

    def _goodbye(self, now: float, lead: list | None = None, sit: str = "goodbye") -> list[dict]:
        self.done = True
        self.turn = "idle"
        self._log(now, "goodbye")
        return [self._say(now, "goodbye", (lead or []) + [self.coach.part(sit)]),
                {"type": "summary", "summary": self.summary(now)}]

    def goodbye(self, now: float) -> list[dict]:
        """The session cap is near: a warm goodbye line, then the summary."""
        if self.done:
            return []
        return self._goodbye(now, sit="time_up")

    # =========================================================================================
    # speaking
    # =========================================================================================
    def _say(self, now: float, kind: str, parts: list, **extra) -> dict:
        self.tutor_busy = True
        self.tutor_busy_since = now
        self.turn = "mynah_speaking"
        if extra.pop("next_q", False) and self.q:
            self.q["asked_at"] = now
        if self.q:
            self.q["restart_silence"] = not extra.pop("keep_silence", False)
        return {"type": "say", "kind": kind, "parts": parts, **extra}

    def _ask_parts(self) -> list:
        """"आम वाले रास्ते पर +10 है, केले वाले पर +5। कहाँ चलें? नंबर बोलो!" """
        if not self.offer:
            return []
        paths = sorted(self.offer["paths"], key=lambda p: p["id"])
        parts = []
        if self.level >= 3 and LEVELS[self.level].show != "all":
            parts.append(self.coach.part("at_dot", **{"from": self.offer["at"]}))
        for i, p in enumerate(paths):
            parts.append(self.coach.part("path_first" if i == 0 else "path_next", **self._slots(p)))
        parts.append(self.coach.part("ask_tail"))
        return parts

    def _ask_text(self) -> str:
        return " ".join(math_coach.text_of(self.render(p)) for p in self._ask_parts())

    def _slots(self, p: dict) -> dict:
        op = p["op"]
        return {"fruit": p["fruit"], "op": op, "from": p["from"], "k": op["n"], "t": op["times"],
                "n": op["n"] if op["tag"] == "skip_n" else None}

    def render(self, part: tuple) -> list:
        """A say part as pieces (for the page text and for joining clips with no key)."""
        if part[0] == "text":
            return [("t", part[1])]
        _, sit, i, slots = part
        tmpl = math_coach.line(self.lang, sit, i)
        return math_coach.render(self.lang, tmpl, slots, lambda f: FRUIT_NAMES[f][self.lang])

    def text_of(self, parts: list) -> str:
        return " ".join(math_coach.text_of(self.render(p)) for p in parts)

    # =========================================================================================
    # helpers and reports
    # =========================================================================================
    def _targets(self) -> dict[int, dict]:
        return {p["to"]: p for p in self.offer["paths"]} if self.offer else {}

    def _path(self, pid: str | None) -> dict | None:
        if not self.offer or pid is None:
            return None
        return next((p for p in self.offer["paths"] if p["id"] == pid), None)

    def _offer_public(self, offer: dict) -> dict:
        return {"at": offer["at"], "egg": offer["egg"], "egg_rolled": offer.get("egg_rolled", False),
                "paths": [{k: p[k] for k in ("id", "from", "to", "fruit", "hops")} | {"label": p["op"]["label"],
                          "tag": p["op"]["tag"]} for p in offer["paths"]],
                "eaten": self.puzzle.eaten, "planned": max(self.puzzle.planned, self.puzzle.eaten + 1)}

    def _log(self, now: float, event: str, **data) -> None:
        self.log.append({"t": round(now - self.started_at, 3), "event": event, **data})

    def snapshot(self) -> dict:
        return {"level": self.level, "turn": self.turn, "paused": self.paused, "done": self.done,
                "eggs": self.eggs, "fruits": self.fruits, "chosen": self.q.get("chosen") if self.q else None,
                "rung": self.q.get("rung", 0) if self.q else 0}

    def summary(self, now: float) -> dict:
        ans = self.answers
        first = [a for a in ans if a["first_try"]]
        times = [a["think_s"] for a in first]
        stars = 0
        for e in self.egg_results:
            share = e["alone"] / max(1, e["fruits"])
            stars += 3 if share >= 0.8 else 2 if share >= 0.5 else 1
        fast, seen = [], set()
        for a in ans:
            if a["fluent"] and a["fact"] not in seen:
                seen.add(a["fact"])
                fast.append(f"{a['fact']} = {a['to']}")
        return {
            "mode": "maths",
            "level": self.level,
            "levels_played": sorted({a["level"] for a in ans} | {self.level}),
            "language": self.lang,
            "seconds": round(max(0.0, now - self.started_at), 1),
            "stars": stars,
            "eggs": self.eggs,
            "fruits": self.fruits,
            "questions": len(ans),
            "first_try": len(first),
            "first_try_pct": round(100 * len(first) / len(ans)) if ans else 0,
            "median_answer_s": round(statistics.median(times), 1) if times else None,
            "strong_tags": self._strong_tags(),
            "fast_facts": fast[-8:],
            "practise_next": [{"fact": f["fact"], "answer": f["to"], "tag": f["tag"], "from": f["from"], "op": f["op"]}
                              for f in self.practise],
            "helped": self.helps,
            "counting_on": self.counting_on,
            "unsure": self.unsure,
            "commands": self.commands,
            "finished": self.done,
        }


def fact_answer(x: int, op: dict) -> str:
    """'27 + 5 = 32' for the practise chips (the code computes it, never a model)."""
    from .math_puzzles import apply_op
    return f"{fact_text(x, op)} = {apply_op(op, x)}"
