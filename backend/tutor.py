"""Buddy, the reading teacher: a strict, patient, line-by-line state machine.

It follows the Reading Buddy teaching spec:

  SESSION_START              greet, name the poem, read the opening line, "your turn"
  CHILD_READING              follow the child word by word against the text
  STALL_PROMPT               stuck mid-line: the next 2-3 words as a phrase; still stuck: the rest
                             of the line; still silent: "Take your time. I'm here to help."
  UNCERTAIN_AUDIO            an unclear transcript: "Can you read it again?" (never a mistake)
  INDIVIDUAL_WORD_CORRECTION a finished line with confirmed wrong or skipped words: each word,
                             said alone, repeated by the child until it is recognised
  COMPLETE_LINE_DEMONSTRATION / COMPLETE_LINE_REPETITION
                             Buddy reads the whole original line, the child reads it again
  LINE_COMPLETED / STANZA_COMPLETED / LINE_SKIPPED / SESSION_COMPLETED

Mistakes are counted per line: each confirmed wrong or skipped word in a reading, and each
wrong attempt at a practice word. Silence, noise, unclear transcripts, fillers and quick
self-corrections never count. More than `max_line_mistakes` on a line: "That's okay! Leave
this line. We should move on." Skipped lines are named at the end and in the parent summary.

Matching is strict: only spelling and script variants from the speech model (nukta, anusvara,
vowel length, case, and known mishearings learned from correct readings) count as the word.

Pure and clock-injected: every method takes `now` (seconds), so the same code runs live and
in offline replay. It returns actions; the caller turns `say` actions into audio.
"""
import random
from collections import deque
from dataclasses import dataclass, field

from .aligner import AlignConfig, align
from .coach import Coach
from .content import Text
from .normalize import diff_kind, similarity, sound_similarity, sounds_same, tokenize


def _strict_align() -> AlignConfig:
    return AlignConfig(match_thr=0.85, short_match_thr=0.9, ins_cost=1.0)


# a child asking to stop (Rule 6: respect fatigue): "stop", "I'm tired", "बस", "થાકી ગયો"
_BREAK_WORDS = {"stop", "tired", "break", "enough", "बस", "रुको", "थक", "थका", "थकी", "थक गया", "બસ", "થાક્યો", "થાકી", "થાકી ગયો", "રોકો"}


# spoken commands (only short utterances that are not words of the current line count)
_COMMANDS = {
    "again": {"again", "repeat", "phir se", "fir se", "dobara", "फिर से", "दोबारा", "एक बार और", "ફરીથી", "ફરી", "ફરી થી"},
    "next": {"next", "skip", "next line", "aage", "आगे", "अगला", "अगली", "આગળ", "પછીનું", "next one"},
    "help": {"help", "help me", "madad", "मदद", "बताओ", "मदद करो", "મદદ", "મદદ કર", "શું છે"},
    "resume": {"continue", "resume", "start", "go", "lets go", "let's go", "chalo", "चलो", "शुरू", "शुरू करो", "ચાલો", "ચાલ", "શરૂ કર"},
}


@dataclass
class TutorConfig:
    stall_mid_s: float = 3.0          # silence after speech end before helping mid-line (was 2.0: interrupted thinking pauses)
    young_stall_mid_s: float = 3.4    # the same for Grade 1 and pre-primary texts: young readers decode slowly
    echo_stall_mid_s: float = 4.5     # pre-primary rhymes: the child is recalling a line Buddy just said
    echo_lenient: bool = True         # pre-primary rhymes: slips are 'helped', not drilled (oral repetition is the goal)
    adaptive_stall: bool = True       # learn the reader's own thinking pauses (REQ-STALL-TIMING)
    stall_gap_k: float = 1.3          # mid-line limit = k x the median of this reader's resumed pauses...
    stall_mid_max_s: float = 5.0      # ...but never more than this
    stall_line_start_s: float = 4.0   # longer at a line or verse end (a normal pause)
    stall_text_start_s: float = 6.0   # before the first word
    after_tutor_s: float = 3.5        # give the child longer to start right after Buddy speaks
    drill_wait_s: float = 4.0         # silence before Buddy says the practice word again
    self_correct_s: float = 2.0       # wait this long for a self-correction at a segment end
    max_line_mistakes: int = 10       # more than this on one line: leave it and move on
    silent_reprompts: int = 2         # demonstrations on silence before "Take your time"
    prompt_words: int = 3             # a stall prompt: at most this many words, never past a comma
    uncertain_gap_s: float = 10.0     # ask "can you read it again?" at most this often
    speaking_max_s: float = 10.0      # safety expiry for a speech_start without transcript
    min_reliability: float = 0.5      # share of a segment that must match the text to count as reading
    chatter_sim: float = 0.4          # in word practice, words less like the target than this are talk
    vad_silence_ms: int = 300         # matches the x-min-silence-ms sent to Prisma
    align: AlignConfig = field(default_factory=_strict_align)
    # ---- MYNAH behaviour (see TutorConfig.mynah(); the defaults keep the original Reading Buddy rules)
    correction_style: str = "drill"   # "drill": practise each word alone | "rewind": say it right, restart 2-3 words back
    rewind_words: int = 2             # how many words before the slip the child restarts from
    rewind_max: int = 2               # rewinds on one word before practising it alone
    confident_only: bool = False      # a near-miss the speech model may have misheard is not corrected...
    unsure_sim: float = 0.55          # ...when it is at least this similar to the word; a teacher reviews it
    unsure_sim_short: float = 0.75    # short words ("kite" / "bike") need to be closer still
    unsure_sound: float = 0.8         # Hindi/Gujarati: sounds alike once ट/त, ख/क, ी/ि... are folded
    unsure_leading_skip: bool = True  # a 'skipped' first word of an utterance is often just clipped audio
    short_intro: bool = False         # grade texts: greet, name the text, "your turn" (no first-line demo)
    voice_commands: bool = False      # "phir se", "next", "help", "chalo" ... spoken commands
    line_attempts: int = 0            # >0: tries to read a line fully right before moving on (words go to end practice)
    recheck_unsure: bool = False      # an unsure word gets one re-check (a rewind) before it is accepted as misheard
    end_practice: bool = False        # end of the text: practise the missed words one by one, then read it all again
    drill_max: int = 0                # >0: tries per word in word practice before going on to the next word
    converse: bool = False            # off-text speech goes to the understanding layer (backend/understand.py)
    scaffold: bool = False            # stuck or struggling: one word at a time, then build back to the line
    chunk_tries: int = 2              # tries per step of the word-by-word build-up
    coach: bool = False               # varied, situation-aware words and tone (backend/coach.py)
    strict_words: bool = False        # a word that only *looks* close (और/ओर, है/हैं, flower/flowers) is not a match
    model_many_slips: bool = False    # many slips in one line: MYNAH reads the whole line first, then the child
    many_slips_min: int = 3           # ...at least this many confirmed slips...
    many_slips_share: float = 0.4     # ...and at least this share of the line's words
    cheer_every: int = 2              # a fluent reader hears a cheer every this many clean lines
    cheer_wait_s: float = 0.8         # between-line talk waits for a pause; dropped if the child reads on
    chunk_join_s: float = 2.0         # a practice step said in two breaths ("पीछे ... एक") is joined
    # reading speed (words per minute) that counts as fast, by grade: pre-primary, 1, 2, 3, 4+
    # (around the NIPUN Bharat / ASER oral reading fluency benchmarks)
    fast_wpm: tuple = (45, 50, 65, 80, 95)
    flow_cheer_gap: int = 3           # a reader who never pauses hears a one-word "wah!" at most every 3 lines
    follow_ahead: bool = False        # a child who reads on past a line with a slip is followed; the slip is
    fixup_wait_s: float = 1.2         # ...fixed once they stop, then they carry on from where they stopped

    @classmethod
    def mynah(cls) -> "TutorConfig":
        """MYNAH: intervene only when sure, restart a few words back, short intro, voice commands."""
        return cls(correction_style="rewind", confident_only=True, short_intro=True, voice_commands=True,
                   echo_lenient=False, line_attempts=3, recheck_unsure=True, end_practice=True, drill_max=3,
                   converse=True, scaffold=True, coach=True, strict_words=True, model_many_slips=True,
                   follow_ahead=True)


TODO, READ, HELPED, PRACTISE, SKIPPED = "todo", "read", "helped", "practise", "skipped"
_RANK = {TODO: 0, READ: 1, HELPED: 2, SKIPPED: 3, PRACTISE: 4}


class TutorEngine:
    def __init__(self, text: Text, cfg: TutorConfig | None = None, now: float = 0.0, seed: int = 0):
        self.text = text
        self.cfg = cfg or TutorConfig()
        self.words = text.words
        self.N = len(self.words)
        self.n_lines = len(text.line_words)
        self.status = [TODO] * self.N
        self.state = "SESSION_START"
        self.p = 0                      # next expected word
        self.line = 0                   # line being read
        self.mode = "read"              # "read" | "drill"
        self.repeat = False             # COMPLETE_LINE_REPETITION: Buddy just read this line
        self.line_errors: set[int] = set()
        self.free: set[int] = set()     # words Buddy just said: the child may go on past them
        self.drill: list[int] = []      # words still to practise, in order
        self.drill_heard: list[str] = []
        self.mistakes: dict[int, int] = {}
        self.line_hard_words: dict[int, set[int]] = {}
        self.completed_lines: list[int] = []
        self.skipped_lines: list[int] = []
        self.stall_level = 0
        self.silent_count = 0
        self.last_uncertain = -1e9
        self.pending: list[str] = []
        self.pending_since = 0.0
        self.pending_after_reading = False
        self.speaking = False
        self.speech_started_at = 0.0
        self.tutor_busy = False
        self.tutor_busy_since = 0.0
        self.tutor_spans: list[list] = []
        self.last_activity = now
        self.last_tutor_end = -1.0
        self.last_speech_end = now
        self.started_at = now
        self.fragment = False
        self.done = False
        self.paused = False
        self._finish_actions: list[dict] = []
        self.log: list[dict] = []
        self.rng = random.Random(seed)
        self.counts = {"prompts": 0, "corrections": 0, "attempts": 0, "practised": 0, "praise": 0, "skips": 0}
        self.echo = getattr(text, "pre_primary", False)  # pre-readers: Buddy reads every line first
        self.young = str(text.grade).split("-")[0].strip().lower() in ("1", "0", "nursery", "lkg", "ukg")
        self.pause_gaps: list[float] = []   # mid-line pauses after which the reader went on by themselves
        self._gap_open = False
        self.review: list[dict] = []        # near-misses MYNAH did not correct: for a teacher to check
        self.rewinds: dict[int, int] = {}   # rewinds per word
        self.rewound: set[int] = set()      # words being re-read after a rewind
        self.commands: list[str] = []
        self._talk_log: list[list] = []
        self.round = 1                      # 2 = reading the whole text again after end practice
        self.round_over = False             # set when the last line is done (finish, or end practice starts)
        self.phase = "reading"              # "reading" | "end_practice"
        self.missed: list[int] = []         # words not read right after every try: practised at the end
        self.missed_first_round: list[int] = []
        self.line_tries: dict[int, int] = {}
        self.rechecked: set[int] = set()    # unsure words already re-checked once
        self.unsure_now: set[int] = set()   # unsure words in the current line's errors (not mistakes)
        self.drill_tries: dict[int, int] = {}
        self.chunks: list[tuple[int, int]] = []  # word-by-word build-up steps (spans), when mode == "chunk"
        self.chunk_try = 0
        self.scaffolded: set[int] = set()    # lines already taken word by word
        self.awaiting = False                # waiting for the understanding layer
        self.last_converse = -1e9
        self.understood: list[dict] = []
        # ---- the coach: varied words and tone, adapted to how the reading is going
        self.coach = Coach(text.language, seed) if self.cfg.coach else None
        self.clean_streak = 0               # lines in a row read right first time, with no help
        self.recent = deque(maxlen=4)       # recent lines: True = the child struggled on it
        self.line_had_help: set[int] = set()  # lines with a hint, a correction or word-by-word
        self.milestones: set[str] = set()   # halfway / almost_end / last_line, once per round
        self.accepted: dict[str, set[str]] = {}  # heard forms accepted for a word after a re-check
        self.model_now: list[int] = []      # accepted-but-unclear words: MYNAH says them once at the line end
        self.chunk_rechecked = False
        self.unsure_heard: dict[int, str] = {}  # what was heard for a word being re-checked
        self.deferred: dict | None = None   # between-line talk waiting for a pause
        self.misread: set[int] = set()      # words read as a different word (not skipped)
        self.chunk_hold: dict | None = None  # the first part of a practice step, waiting for the rest
        self.pace = deque(maxlen=4)         # (words, seconds) of the latest reading utterances
        self.fast_streak = 0                # clean lines in a row read fast
        self.fast_lines = 0
        self.praise_owed = False            # a cheer was dropped because the child read straight on
        self.last_flow_line = -99
        self.fixups: list[int] = []         # slips in lines the child already read past: fixed when they stop
        self.fixup_since = 0.0
        self.fix_resume: tuple[int, int] | None = None  # (line, word) to go back to after the fixes
        self._reading_on = False            # inside one utterance that runs on into the next line
        self.chunk_halves: set[tuple[int, int]] = set()  # the build-up steps (line halves) of the plan
        self.recent_replies: list[str] = []  # MYNAH's latest answers to the child: never said twice running

    # ----- inputs -------------------------------------------------------------
    def start(self, now: float) -> list[dict]:
        """SESSION_START: greet, name the poem, demonstrate the opening line, invite the child."""
        self.last_activity = now
        start, end = self._line_range(0)
        self._set_state("TEACHER_DEMONSTRATION", now)
        if self.cfg.short_intro and not self.echo and not self.young:
            # older readers: no demonstration, so the child reads within a few seconds
            return [self._say(now, "intro", [("phrase", "welcome"), ("phrase", "today"), ("title",),
                                             ("phrase", "your_turn_first")])]
        return [self._say(now, "intro", [("phrase", "welcome"), ("phrase", "today"), ("title",),
                                         ("phrase", "listen_first"), ("span", start, end), ("phrase", "read_with_me")])]

    def restart_clock(self, now: float) -> None:
        self.last_activity = now

    def pause(self, now: float) -> None:
        """Paused by the child or grown-up: nothing happens until resume."""
        self.paused = True
        self.pending = []
        self._log(now, "pause")

    def resume(self, now: float) -> None:
        self.paused = False
        self.speaking = False
        self.last_activity = now
        self._log(now, "resume")

    def on_speech_start(self, now: float) -> list[dict]:
        self._drop_deferred(now)
        if self.fixups:
            self.fixup_since = now  # still reading on: fix the earlier slips when they stop
        if self._gap_open and self.mode == "read" and not self.tutor_busy:
            # the reader paused mid-line and carried on alone: remember how long they needed
            self.pause_gaps = (self.pause_gaps + [now - self.last_speech_end])[-6:]
        self._gap_open = False
        self.speaking = True
        self.speech_started_at = now
        return []

    def mid_limit(self) -> float:
        """How long to wait mid-line before helping: per level, then adapted to this reader's pauses."""
        cfg = self.cfg
        base = cfg.echo_stall_mid_s if self.echo else cfg.young_stall_mid_s if self.young else cfg.stall_mid_s
        if not cfg.adaptive_stall or len(self.pause_gaps) < 2:
            return base
        gaps = sorted(self.pause_gaps)
        med = gaps[len(gaps) // 2] if len(gaps) % 2 else (gaps[len(gaps) // 2 - 1] + gaps[len(gaps) // 2]) / 2
        return min(cfg.stall_mid_max_s, max(base, cfg.stall_gap_k * med))

    def on_transcript(self, text: str, now: float, latency_ms: float = 0.0,
                      duration_ms: float | None = None) -> list[dict]:
        self.speaking = False
        speech_end = now - latency_ms / 1000.0 - self.cfg.vad_silence_ms / 1000.0
        speech_start = speech_end - (duration_ms or 0) / 1000.0
        self.last_activity = max(self.last_activity, speech_end)
        self.last_speech_end = speech_end
        self._log(now, "transcript", text=text)
        tokens = tokenize(text)
        if tokens:
            self._drop_deferred(now)
        if self.done or not tokens:
            return []
        if self.paused:  # on a break, MYNAH only listens for "chalo" / "let's go"
            if self.cfg.voice_commands and self._command(tokens) == "resume":
                return self._voice_resume(now)
            return []
        self.silent_count = 0
        if self._asks_for_break(tokens):
            return self._take_break(now)
        if self.cfg.voice_commands:
            cmd = self._command(tokens)
            if cmd and cmd != "resume":
                return self._do_command(cmd, now)
        # speech that overlapped Buddy's own voice was partly muted: never count it as a mistake
        self.fragment = any(a < speech_end and (b is None or b > speech_start) for a, b in self.tutor_spans)
        if self.mode == "drill":
            return self._drill_attempt(tokens, now)
        if self.mode == "chunk":
            return self._chunk_attempt(tokens, now)
        if duration_ms and duration_ms > 300 and not self.fragment:
            self.pace.append((len(tokens), duration_ms / 1000.0))  # how fast the child is reading
        # a held word or two may be a misread the next words confirm; more than that was talk
        batch = (self.pending if len(self.pending) <= 2 else []) + tokens
        self.pending = []
        return self._read(batch, now)

    def on_partial(self, text: str, now: float) -> int | None:
        """A partial transcript while the child is still speaking (Sarvam / browser STT).

        It only moves the live highlight: nothing is marked read or wrong until the final
        transcript, so a half-heard word can never trigger a correction. Returns the index just
        past the last word the child has (so far) read in order, or None."""
        if self.done or self.paused:
            return None
        self.speaking = True
        self.speech_started_at = now  # still talking: keep the stall timer quiet
        follow_chunk = self.mode == "chunk" and self.cfg.follow_ahead and self.fix_resume is None
        if (self.mode != "read" and not follow_chunk) or self.tutor_busy or self.p >= self.N:
            return None
        tokens = tokenize(text)
        if not tokens:
            return None
        al = align(tokens, self.words, self.p, self.cfg.align, frozenset(self.free))
        # follow the child across lines (several lines in one breath), within a few lines
        end_line = self.line + (4 if self.cfg.follow_ahead else 1)
        upto = None
        for op in al.ops:
            if op[0] == "match" and op[3] >= self.cfg.align.match_thr:
                j = max(op[2])
                if j >= self.p and self.words[j].line <= end_line:
                    upto = j + 1
        return upto

    def on_tutor_audio_start(self, now: float) -> None:
        self.tutor_busy = True
        self.tutor_busy_since = now

    def on_tutor_audio_end(self, now: float) -> None:
        self.tutor_busy = False
        self.last_activity = max(self.last_activity, now)
        self.last_tutor_end = now
        if self.tutor_spans and self.tutor_spans[-1][1] is None:
            self.tutor_spans[-1][1] = now
        self.tutor_spans = self.tutor_spans[-4:]
        if self.state in ("TEACHER_DEMONSTRATION", "STALL_PROMPT", "COMPLETE_LINE_DEMONSTRATION",
                          "UNCERTAIN_AUDIO", "LINE_COMPLETED", "STANZA_COMPLETED", "LINE_SKIPPED"):
            self._set_state("COMPLETE_LINE_REPETITION" if self.repeat else "CHILD_READING", now)

    def tick(self, now: float) -> list[dict]:
        if self.done or self.paused or self.state == "SESSION_START":
            return []  # nothing before the session has started
        if self.tutor_busy:
            if now - self.tutor_busy_since <= 20:
                return []
            self.on_tutor_audio_end(now)  # the client never acknowledged
        if self.speaking:
            if now - self.speech_started_at <= self.cfg.speaking_max_s:
                return []
            self.speaking = False
        cfg = self.cfg
        if self.deferred:  # the child paused after the line: now MYNAH cheers
            if now - self.deferred["at"] < cfg.cheer_wait_s:
                return []
            d, self.deferred = self.deferred, None
            if any(p[0] == "coach" and p[1].startswith("cheer") for p in d["parts"]):
                self.praise_owed = False
            return [self._say(now, d["kind"], d["parts"])]
        idle = now - self.last_activity
        just_spoke = self.last_activity == self.last_tutor_end  # nothing heard since Buddy spoke

        if self.awaiting:
            if now - self.awaiting_since < 4.0:
                return []
            self.awaiting = False  # the understanding layer never answered
        if self.mode == "chunk" and self.chunk_hold:  # the child said part of the step, then paused
            if now - self.chunk_hold["at"] < cfg.chunk_join_s:
                return []
            held, self.chunk_hold = self.chunk_hold["tokens"], None
            return self._chunk_attempt(held, now, final=True)
        if self.mode == "chunk":
            if self.silent_count > cfg.silent_reprompts:
                return []
            if idle >= max(cfg.drill_wait_s, cfg.after_tutor_s if just_spoke else 0):
                self.silent_count += 1
                if self.silent_count > cfg.silent_reprompts:
                    return [self._say(now, "take_time", [self._c("take_time", "take_time")])]
                a, b = self.chunks[0]
                return [self._say(now, "chunk", [("span", a, b)], chunk=[a, b])]
            return []
        if self.mode == "drill":
            if self.silent_count > cfg.silent_reprompts:
                return []  # we said "take your time": wait for the child
            if idle >= max(cfg.drill_wait_s, cfg.after_tutor_s if just_spoke else 0):
                return self._silence(now, word=True)
            return []

        if self.pending:
            if now - self.pending_since < cfg.self_correct_s:
                return []  # give the child time to correct themselves
            return self._resolve_pending(now)
        if self.fixups and self.mode == "read":  # slips in lines the child read past
            # stopped at a line end: a short wait. Stopped mid-line: they are probably thinking,
            # so wait as long as MYNAH would before offering a hint.
            wait = cfg.fixup_wait_s if self.p == self._line_range(self.line)[0] else max(cfg.fixup_wait_s, self.mid_limit())
            if now - self.fixup_since < wait:
                return []
            return self._start_fixups(now)

        start, end = self._line_range(self.line)
        if self.p == 0 and self.stall_level == 0:
            limit = cfg.stall_text_start_s
        elif self.p == start and self.stall_level == 0:
            limit = cfg.stall_line_start_s
        else:
            limit = self.mid_limit()
        if just_spoke:
            limit = max(limit, cfg.after_tutor_s)
        if idle < limit:
            return []
        if self._errors_in_line():
            return self._check_line(now)  # stopped after a slip: practise what was read so far
        return self._stall(now)

    # ----- CHILD_READING / WORD_ALIGNMENT --------------------------------------
    def _read(self, batch: list[str], now: float) -> list[dict]:
        al = align(batch, self.words, self.p, self.cfg.align, frozenset(self.free))
        ops = self._vet_ops(al.ops, batch)
        last_match = max((k for k, op in enumerate(ops) if op[0] == "match"), default=-1)
        matches = [op for op in ops if op[0] == "match"]
        content = sum(1 for op in matches if any(not self.words[j].short for j in op[2]))
        sure = sum(len(op[1]) for op in matches if op[3] >= self.cfg.align.good_sim)
        # near-misses lined up with their own words ("उसका" for "उसमें", "पीला" for "पीले") are reading
        # too, just wrong: a line read with many slips must be corrected, not taken for chatter
        near = sum(1 for op in ops if op[0] == "sub" and op[3] >= self.cfg.align.near_sim) if self.cfg.strict_words else 0
        on_text = sure + near
        if len(batch) >= 2 and (on_text / len(batch) < self.cfg.min_reliability or (content == 0 and near < 2)):
            # mostly not the text: talk, noise or an unclear transcript. Never a mistake.
            self.pending = []
            self._log(now, "uncertain", text=" ".join(batch))
            if self.fragment:
                return []
            if self.cfg.converse:
                return self._converse(" ".join(batch), now)
            return self._uncertain(now)
        if self.cfg.strict_words and last_match >= 0:
            # misread words after the last right one ("...पीला फूला मिलता") are reading, not a pause
            # to wait out: judge them now. Only the very last word is held, in case the child
            # corrects it in the next breath.
            for k in range(last_match + 1, len(ops) - 1):
                if ops[k][0] == "sub" and ops[k][3] >= self.cfg.align.near_sim:
                    last_match = k
        if last_match < 0 and not any(op[0] == "sub" for op in ops):
            # nothing recognisable yet: hold it in case the next words show it was a misread
            if not self.fragment:
                self.pending = batch[-3:]
                self.pending_since = self.last_speech_end
                self.pending_after_reading = False
            return []
        if al.start < self.p:
            self._log(now, "restart", frm=self.p, to=al.start)  # Situation E: follow the child
            self.p = max(al.start, self._line_range(self.line)[0])
        p_before = self.p
        actions: list[dict] = []
        passed = False  # a line with a slip was read past in this utterance
        line_before = self.line
        # while Buddy talks the mic is muted, which can only cut off the START of a segment:
        # in such a segment, misses before the first matched word are not the child's mistakes
        first_match = next((k for k, op in enumerate(ops) if op[0] == "match"), len(ops))
        muted_until = first_match if self.fragment else 0
        for k, op in enumerate(ops[: last_match + 1] if last_match >= 0 else ops):
            kind = op[0]
            idxs = op[2] if kind == "match" else [op[2] if kind == "sub" else op[1]] if kind != "ins" else []
            for j in idxs:
                if self.words[j].line < self.line:
                    continue  # re-reading an earlier line: just follow
                if self.words[j].line > self.line:
                    # the child read on into the next line in the same breath: follow them
                    if self.cfg.follow_ahead and self._errors_in_line():
                        actions += self._pass_line(now)  # the slip is fixed when they stop
                        passed = True
                    else:
                        self._reading_on = self.cfg.follow_ahead
                        actions += self._finish_line(now)
                        self._reading_on = False
                    if self.mode == "drill" or self.done or self.state == "REWIND" or self.phase == "end_practice":
                        return actions  # stop here: the child goes back to practise this line
                if kind == "match":
                    self.line_errors.discard(j)
                    self._mark(j, HELPED if j in self.free else READ)
                elif kind == "del" and j in self.free:
                    self._mark(j, HELPED)  # Buddy said it; the child carried on after it
                elif kind == "sub" and self.cfg.confident_only and self._maybe_misheard(batch[op[1]], j, op[3]):
                    # close to the word: perhaps the child said it right and the speech model
                    # misheard. Not sure: one re-check (it is never counted as a mistake); if it is
                    # heard the same way again, accept it and let a teacher check it later.
                    self._judge_unsure(j, batch[op[1]], op[3], now)
                elif (kind == "del" and self.cfg.confident_only and self.cfg.unsure_leading_skip
                      and k < first_match and j == p_before):
                    # the very first word of what we heard is missing: the start of the speech was
                    # probably cut off (the mic opening, the speech model's VAD), not skipped
                    self._mark(j, READ)
                    self._unsure(j, "(start not heard)", 0.0, now)
                elif k >= muted_until:
                    self.line_errors.add(j)  # a confirmed wrong or skipped word
                    if kind == "sub":
                        self.misread.add(j)
                self.p = j + 1
        if last_match < len(ops) - 1:
            trailing = [batch[op[1]] for op in ops[last_match + 1:] if op[0] in ("ins", "sub")]
            if trailing and not self.fragment:
                self.pending = trailing[-3:]
                self.pending_since = self.last_speech_end
                self.pending_after_reading = True
        if self.p > p_before:
            start_l, end_l = self._line_range(self.line)
            self._gap_open = start_l < self.p < end_l  # stopped inside a line: a thinking pause starts
            self.stall_level = 0
            self.free = {j for j in self.free if j >= self.p}
            self.last_activity = max(self.last_activity, now)
            self._log(now, "progress", frm=p_before, to=self.p)
            actions.append({"type": "progress"})
        if self.p >= self._line_range(self.line)[1] and not self.pending:
            if self.cfg.follow_ahead and self.line > line_before and self._errors_in_line():
                actions += self._pass_line(now)  # several lines in one go: fix them all once the child stops
                passed = True
            else:
                actions += self._finish_line(now)
        if passed or self.fixups:
            self.fixup_since = max(self.fixup_since, now)
        return actions

    # ----- following a child who reads on past a slip ---------------------------------
    def _pass_line(self, now: float) -> list[dict]:
        """The child read on past a line with a slip. A teacher doesn't drag them back mid-flow:
        the line is done, its slips are noted, and they are fixed once the child stops."""
        L = self.line
        errs = sorted(self._errors_in_line())
        sure = []
        for w in errs:
            if w in self.unsure_now:  # can't re-check a line they've left: accept it, flag it
                self._mark(w, READ)
                self._unsure(w, self.unsure_heard.get(w, "(close, not clear)"), 0.0, now)
            else:
                sure.append(w)
                self._mark(w, PRACTISE)
                if w not in self.fixups:
                    self.fixups.append(w)
                if self.cfg.end_practice and self.round == 1 and w not in self.missed:
                    self.missed.append(w)  # if there is no time to fix it now, it is practised at the end
        self.unsure_now.difference_update(errs)
        self.mistakes[L] = self.mistakes.get(L, 0) + len(sure)
        self.line_hard_words.setdefault(L, set()).update(sure)
        self.counts["corrections"] += 1 if sure else 0
        self._log(now, "read_past", line=L, words=sure)
        self.completed_lines.append(L)
        self._set_state("LINE_COMPLETED", now, line=L)
        self._line_outcome(True)
        self._next_line(now)
        if self.round_over:  # it was the last line: the end practice covers the slips
            self.round_over = False
            self.fixups = []
            return [{"type": "progress"}] + self._finish_actions
        return [{"type": "progress"}]

    def _start_fixups(self, now: float) -> list[dict]:
        """The child stopped: fix each slip they read past (the word with the two before it,
        said by MYNAH, then by the child), then they carry on from where they stopped."""
        steps = []
        for j in self.fixups[:3]:  # a few at most; the rest wait for the end practice
            start = self._line_range(self.words[j].line)[0]
            steps.append((max(start, j - self.cfg.rewind_words), j + 1))
        self.fixups = []
        self.fix_resume = (self.line, self.p)
        self.mode = "chunk"
        self.chunks = steps
        self.chunk_halves = set()
        self.chunk_try = 0
        self.chunk_rechecked = False
        self.chunk_hold = None
        self.silent_count = 0
        self.pending = []
        self.free.clear()
        a, b = steps[0]
        self._set_state("FIX_EARLIER", now, steps=steps)
        self._log(now, "fix_earlier", steps=steps)
        return [{"type": "progress"},
                self._say(now, "fix_earlier", [self.coach.part("fix_earlier") if self.coach else ("phrase", "try_again"),
                                                ("span", a, b), self._c("your_turn", "now_you_try")], chunk=[a, b])]

    def _resume_after_fixups(self, now: float, lead: list) -> list[dict]:
        L, p = self.fix_resume
        self.fix_resume = None
        self.mode = "read"
        self.repeat = False
        self.line, self.p = L, p
        self.stall_level = 0
        self.line_errors = {j for j in self.line_errors if self.words[j].line == L}
        self._set_state("CHILD_READING", now, line=L, resume=p)
        self._log(now, "resume_after_fix", line=L, word=p)
        return [{"type": "progress"}, self._say(now, "carry_on", lead + [self._c("carry_on", "next_line")])]

    def _resolve_pending(self, now: float) -> list[dict]:
        """A held word with no follow-up: a skip ahead, a misread then a stop, or just noise."""
        held, self.pending = self.pending, []
        if not self.pending_after_reading or len(held) > 2 or self.p >= self.N:
            return []
        good = self.cfg.align.good_sim
        end = self._line_range(self.line)[1]
        ahead = next((k for k in range(self.p + 1, min(end, self.p + 4))
                      if similarity(held[0], self.words[k].norm) >= good), None)
        if ahead is not None:  # "...the tree and together": the word before was skipped
            self.line_errors.update(j for j in range(self.p, ahead) if j not in self.free)
            self._mark(ahead, READ)
            self.p = ahead + 1
        elif max(similarity(t, self.words[self.p].norm) for t in held) >= 0.3:
            # a misread, then a stop: the same sure / not-sure judgement as mid-line
            t = max(held, key=lambda x: similarity(x, self.words[self.p].norm))
            sim = similarity(t, self.words[self.p].norm)
            if self.cfg.strict_words and t in self.accepted.get(self.words[self.p].norm, ()):
                self._mark(self.p, READ)
            elif self.cfg.confident_only and self._maybe_misheard(t, self.p, min(sim, 0.84)):
                self._judge_unsure(self.p, t, sim, now)
            else:
                self.line_errors.add(self.p)
                self.misread.add(self.p)
            self.p += 1
        else:
            return []
        self._log(now, "progress", to=self.p)
        if self.p >= end:
            return [{"type": "progress"}] + self._finish_line(now)
        return [{"type": "progress"}]

    def _check_line(self, now: float) -> list[dict]:
        """The child stopped partway after a slip: practise the words read wrong so far."""
        if self.echo and self.cfg.echo_lenient:
            return self._stall(now)  # a rhyme: just help with the next words, no drilling
        return self._start_correction(sorted(self._errors_in_line()), now)

    def _finish_line(self, now: float) -> list[dict]:
        errs = sorted(self._errors_in_line())
        if errs and self.echo and self.cfg.echo_lenient:
            for j in errs:  # repeated after Buddy, imperfectly: counts as 'with help', never drilled
                self._mark(j, HELPED)
            self.line_errors.clear()
            self._log(now, "echo_slips_accepted", words=errs)
            errs = []
        if errs:
            return self._start_correction(errs, now)
        L = self.line
        end = self._line_range(L)[1]
        was_repeat = self.repeat
        if self.rewound:  # re-read right after a rewind: those words were practised
            self.counts["practised"] += len(self.rewound)
            self.rewound.clear()
        self.completed_lines.append(L)
        self._set_state("LINE_COMPLETED", now, line=L)
        struggled = was_repeat or L in self.line_had_help
        self._line_outcome(struggled)
        stanza_end = self.words[end - 1].stanza_end
        self._next_line(now)
        if self.round_over:
            self.round_over = False
            self.model_now = []
            return [{"type": "progress"}] + self._finish_actions
        if self.coach:
            return [{"type": "progress"}] + self._coach_after_line(was_repeat, struggled, stanza_end, now) + self._echo_next(now)
        if was_repeat:
            return [{"type": "progress"}, self._praise(now, "line_done")] + self._echo_next(now)
        if self.words[end - 1].stanza_end:
            self._set_state("STANZA_COMPLETED", now)
            return [{"type": "progress"}, self._praise(now, self.rng.choice(["stanza_done", "keep_going"]))] + self._echo_next(now)
        return [{"type": "progress"}] + self._echo_next(now)

    def _line_outcome(self, struggled: bool) -> None:
        self.recent.append(struggled)
        self.clean_streak = 0 if struggled else self.clean_streak + 1

    def _low_confidence(self) -> bool:
        """Struggled on at least two of the last four lines: be gentler, cheer more often."""
        return sum(self.recent) >= 2

    def _coach_after_line(self, was_repeat: bool, struggled: bool, stanza_end: bool, now: float) -> list[dict]:
        """What MYNAH says between lines, like a teacher sitting beside the child: praise that fits
        what just happened (a fluent streak, a comeback after a slip, a finished verse), and where
        we are ("halfway!", "just a little more!", "last line!"). Mostly short, never the same words
        twice in a row, and silent on many lines so a fluent reader keeps their flow."""
        c = self.coach
        parts, kind = [], "praise"
        fast = not struggled and self.reading_fast()
        self.fast_streak = self.fast_streak + 1 if fast else 0
        self.fast_lines += 1 if fast else 0
        if self._reading_on:
            return []  # mid-utterance: the child is still reading; MYNAH talks where they stop
        if self.fixups:
            return []  # a fix is coming first; praise comes with the carry-on
        if (fast and self.praise_owed and not self.model_now
                and self.line - 1 - self.last_flow_line >= self.cfg.flow_cheer_gap):
            # a fluent, fast reader who never pauses: a one-word "wah!" right away, not a speech.
            # It is over in under a second; any words said under it are forgiven (see _read).
            self.praise_owed = False
            self.last_flow_line = self.line - 1
            self.counts["praise"] += 1
            self._log(now, "coach", said=["cheer_flow"], wpm=self.wpm())
            return [self._say(now, "praise", [c.part("cheer_flow")])]
        if self.model_now:  # a word heard not-quite-right twice: say it once, then go on
            parts += [c.part("gentle_model")] + [("span", j, j + 1) for j in self.model_now[:2]]
            self.model_now = []
            kind = "model_word"
        elif was_repeat:
            parts.append(c.part("cheer_comeback"))
        elif fast and (self.fast_streak == 2 or self.fast_streak % self.cfg.cheer_every == 0 or self.praise_owed):
            parts.append(c.part("cheer_fast"))  # quick and right: say so
        elif not struggled and self.praise_owed:
            parts.append(c.part("cheer_line"))  # the cheer the child read straight past
        elif not struggled and self.clean_streak >= 2 and self.clean_streak % self.cfg.cheer_every == 0:
            parts.append(c.part("cheer_streak" if self.clean_streak == 2 or self.rng.random() < 0.5 else "cheer_line"))
        elif not struggled and self._low_confidence():
            parts.append(c.part("cheer_line"))  # rebuilding confidence: notice every good line
        elif stanza_end:
            parts.append(c.part("stanza_done"))
        # where we are in the text (once each per reading)
        left = self.n_lines - self.line
        milestone = None
        if left == 1 and self.n_lines >= 3:
            milestone = "last_line"
        elif left == 2 and self.n_lines >= 5:
            milestone = "almost_end"
        elif self.line == self.n_lines // 2 and self.n_lines >= 6:
            milestone = "halfway"
        if milestone and milestone not in self.milestones:
            self.milestones.add(milestone)
            if len(parts) == 1 and parts[0][1] in ("stanza_done",):
                parts = []  # one cheerful thing at a time
            parts.append(c.part(milestone))
            if kind == "praise" and len(parts) == 1:
                kind = "milestone"
        if not parts:
            return []
        self.counts["praise"] += 1
        self._log(now, "coach", said=[p[1] for p in parts if p[0] == "coach"], streak=self.clean_streak)
        if self.echo:  # rhymes: MYNAH reads the next line first anyway, so she can cheer right away
            return [self._say(now, kind, parts)]
        # a teacher never talks over a child who is reading on: wait for a pause, else let it go
        self.deferred = {"kind": kind, "parts": parts, "at": now}
        return []

    def _drop_deferred(self, now: float) -> None:
        if self.deferred:
            sits = [p[1] for p in self.deferred["parts"] if p[0] == "coach"]
            self._log(now, "coach_dropped", parts=sits)
            if any(x.startswith("cheer") for x in sits):
                self.praise_owed = True  # owed: said at the next pause, or as a quick "wah!"
            self.deferred = None

    def wpm(self) -> float | None:
        """The child's recent reading speed in words per minute (None until there is enough speech)."""
        words = sum(w for w, _ in self.pace)
        secs = sum(t for _, t in self.pace)
        return 60.0 * words / secs if words >= 5 and secs > 0 else None

    def fast_threshold(self) -> float:
        g = str(self.text.grade).split("-")[0].strip()
        level = int(g) if g.isdigit() else 0
        return self.cfg.fast_wpm[min(level, len(self.cfg.fast_wpm) - 1)]

    def reading_fast(self) -> bool:
        w = self.wpm()
        return w is not None and w >= self.fast_threshold()

    def _c(self, situation: str, phrase: str) -> tuple:
        """The coach's varied wording for a situation, or the fixed phrase without a coach."""
        return self.coach.part(situation) if self.coach else ("phrase", phrase)

    def _echo_next(self, now: float) -> list[dict]:
        """Echo reading for pre-primary rhymes: Buddy says the next line, then the child says it."""
        if not self.echo or self.done or self._reading_on:
            return []  # (the child is already reading this line by themselves)
        start, end = self._line_range(self.line)
        self._set_state("TEACHER_DEMONSTRATION", now, line=self.line)
        # short on purpose: just the line and "your turn" (children talk over long Buddy turns)
        return [self._say(now, "echo_line", [("span", start, end), self._c("your_turn", "now_you_try")])]

    def _next_line(self, now: float) -> None:
        self.line_errors.clear()
        self.free.clear()
        self.repeat = False
        self.mode = "read"
        self.drill = []
        self.stall_level = 0
        self.line += 1
        if self.line >= self.n_lines:
            self.p = self.N
            self.round_over = True
            if self.cfg.end_practice and self.round == 1 and self.missed:
                self._finish_actions = self._begin_end_practice(now)
            else:
                self._finish_actions = self._finish(now)
            return
        self.p = self._line_range(self.line)[0]

    # ----- STALL_PROMPT and UNCERTAIN_AUDIO (never mistakes) ---------------------
    def _stall(self, now: float) -> list[dict]:
        start, end = self._line_range(self.line)
        if self.stall_level == 0:
            # the next 2-3 words as a meaningful phrase: never past a comma or the line end
            stop = self._phrase_end(self.p)
            self._prompted(self.p, stop)
            self.stall_level = 1
            self.counts["prompts"] += 1
            self._set_state("STALL_PROMPT", now, frm=self.p, to=stop, line=self.line)
            self._log(now, "prompt", level=1, line=self.line, frm=self.p, to=stop)
            self.line_had_help.add(self.line)
            return [{"type": "progress"}, self._say(now, "stall_phrase", [self._c("hint", "listen"), ("span", self.p, stop)])]
        if self.stall_level == 1 and self.cfg.scaffold and self.line not in self.scaffolded:
            # still stuck after a hint: take the line one word at a time
            self.stall_level = 2
            self.counts["prompts"] += 1
            return self._start_chunks(now, [self._c("go_slow", "go_slow")])
        if self.stall_level == 1:
            # still stuck: demonstrate the rest of the line and ask the child to say it
            self._prompted(self.p, end)
            self.stall_level = 2
            self.counts["prompts"] += 1
            self._set_state("STALL_PROMPT", now, frm=self.p, to=end, line=self.line)
            self._log(now, "prompt", level=2, line=self.line, frm=self.p, to=end)
            return [{"type": "progress"}, self._say(now, "stall_rest", [("span", self.p, end), self._c("your_turn", "now_you_try")])]
        if self.stall_level == 2:
            self.stall_level = 3  # still silent: no pressure, just wait
            self._log(now, "take_time")
            return [self._say(now, "take_time", [self._c("take_time", "take_time")])]
        return []

    def _uncertain(self, now: float, word: int | None = None) -> list[dict]:
        if now - self.last_uncertain < self.cfg.uncertain_gap_s:
            return []
        self.last_uncertain = now
        self._set_state("UNCERTAIN_AUDIO", now)
        if word is not None:
            return [self._say(now, "uncertain_word", [("phrase", "say_word_again"), ("span", word, word + 1)], word=word)]
        return [self._say(now, "uncertain", [self._c("uncertain", "say_again")])]

    def _silence(self, now: float, word: bool) -> list[dict]:
        """Silence is never a mistake: demonstrate again, then 'take your time', then wait."""
        self.silent_count += 1
        w = self.drill[0]
        self._log(now, "silence", word=w)
        if self.silent_count > self.cfg.silent_reprompts:
            return [self._say(now, "take_time", [self._c("take_time", "take_time")])]
        return [self._say(now, "fix_again", [("span", w, w + 1)], word=w)]

    def _asks_for_break(self, tokens: list[str]) -> bool:
        joined = " ".join(tokens)
        line_words = {self.words[j].norm for j in range(*self._line_range(self.line))}
        return any((t in _BREAK_WORDS and t not in line_words) for t in tokens) or any(
            b in joined for b in _BREAK_WORDS if " " in b)

    def _take_break(self, now: float, lead: list | None = None) -> list[dict]:
        self._log(now, "break_requested")
        self.paused = True
        self.pending = []
        return [self._say(now, "break", lead or [self._c("take_break", "take_break")]), {"type": "pause"}]

    # ----- INDIVIDUAL_WORD_CORRECTION ------------------------------------------
    def _start_correction(self, errs: list[int], now: float) -> list[dict]:
        if self.cfg.line_attempts:  # MYNAH: try the line again (2-word restarts), then move on
            L = self.line
            self.line_had_help.add(L)
            sure_errs = [w for w in errs if w not in self.unsure_now]
            if not sure_errs:  # only 'not sure' words: a re-check, which is not a try
                return self._rewind(errs, now)
            self.line_tries[L] = self.line_tries.get(L, 0) + 1
            start, end = self._line_range(L)
            # many words read as *other* words (skips are often just the speech model losing audio)
            misread = [w for w in sure_errs if w in self.misread]
            if (self.cfg.model_many_slips and self.line_tries[L] == 1 and len(misread) >= self.cfg.many_slips_min
                    and len(misread) >= self.cfg.many_slips_share * (end - start)):
                return self._model_line(errs, now)  # many slips: hear the whole line first
            if self.cfg.scaffold and self.line_tries[L] == 2 and L not in self.scaffolded:
                # struggling twice on this line: slow right down, one word at a time
                sure = [w for w in errs if w not in self.unsure_now]
                for w in sure:
                    self._mark(w, PRACTISE)
                self.line_hard_words.setdefault(L, set()).update(sure)
                self.unsure_now.clear()
                acts = self._add_mistakes(len(sure), now) if sure else None
                if acts is not None:
                    return acts
                return self._start_chunks(now, [self._c("go_slow", "go_slow")])
            if self.line_tries[L] <= self.cfg.line_attempts:
                return self._rewind(errs, now)
            return self._move_on(errs, now)
        if self.cfg.correction_style == "rewind" and self.rewinds.get(errs[0], 0) < self.cfg.rewind_max:
            return self._rewind(errs, now)
        L = self.line
        self.counts["corrections"] += 1
        self._log(now, "correction", line=L, words=errs)
        for j in errs:
            self._mark(j, PRACTISE)
        self.line_hard_words.setdefault(L, set()).update(errs)
        acts = self._add_mistakes(len(errs), now)
        if acts is not None:
            return acts
        self.mode = "drill"
        self.drill = list(errs)
        self.drill_heard = []
        self.silent_count = 0
        self.pending = []
        self.free.clear()
        self.p = self.drill[0]
        w = self.drill[0]
        self._set_state("INDIVIDUAL_WORD_CORRECTION", now, word=w)
        # "Let's practise this word together." then the word alone
        return [{"type": "progress"}, self._say(now, "fix_word", [("phrase", "lets_fix"), ("span", w, w + 1)], word=w)]

    def _rewind(self, errs: list[int], now: float) -> list[dict]:
        """MYNAH's correction: say the word correctly with the words before it, in the poem's own
        rhythm, then the child carries on from two or three words back."""
        L = self.line
        start, end = self._line_range(L)
        # restart before the first *real* slip; a not-sure word before it is not worth going back for
        j = next((w for w in errs if w not in self.unsure_now), errs[0])
        r = max(start, j - self.cfg.rewind_words)
        for w in [w for w in errs if w in self.unsure_now and w < r]:
            self.unsure_now.discard(w)
            self._judge_unsure(w, self.unsure_heard.get(w, "(close, not clear)"), 0.0, now)
        errs = [w for w in errs if w >= r or w not in self.rechecked]
        self.counts["corrections"] += 1
        self.rewinds[j] = self.rewinds.get(j, 0) + 1
        self._log(now, "rewind", line=L, word=j, frm=r, words=errs)
        sure = [w for w in errs if w not in self.unsure_now]
        for w in sure:
            self._mark(w, PRACTISE)
        self.line_hard_words.setdefault(L, set()).update(sure)
        self.unsure_now.clear()
        acts = self._add_mistakes(len(sure), now) if sure else None
        if acts is not None:
            return acts
        self.rewound.update(sure)
        self.mode = "read"
        self.repeat = True  # reading it right now earns "Wonderful! Next line"
        self.line_errors.clear()
        self.pending = []
        self.free.clear()
        self.stall_level = 0
        self.p = r
        self._set_state("REWIND", now, word=j, frm=r)
        if not self.coach:
            lead = ("phrase", "try_again")
        elif not sure:
            lead = self.coach.part("recheck")  # not a mistake: "I didn't hear that clearly"
        elif self.line_tries.get(L, 0) >= 2 or self.rewinds[j] >= 2 or self._low_confidence():
            lead = self.coach.part("slip_again")  # a gentler, slower voice the second time
        else:
            lead = self.coach.part("slip_1")
        return [{"type": "progress"},
                self._say(now, "rewind", [lead, ("span", r, j + 1), self._c("your_turn", "now_you_try")],
                          word=j, frm=r)]

    def _model_line(self, errs: list[int], now: float) -> list[dict]:
        """Many slips in one line (a guess, not reading): restarting two words back would only fix
        the first one. A teacher reads the whole line aloud, slowly, then the child reads it."""
        L = self.line
        start, end = self._line_range(L)
        sure = [w for w in errs if w not in self.unsure_now]
        self.counts["corrections"] += 1
        self._log(now, "model_line", line=L, words=sure)
        for w in sure:
            self._mark(w, PRACTISE)
        self.line_hard_words.setdefault(L, set()).update(sure)
        self.unsure_now.clear()
        acts = self._add_mistakes(len(sure), now)
        if acts is not None:
            return acts
        self.rewound.update(sure)
        self.mode, self.drill, self.repeat = "read", [], True
        self.line_errors.clear()
        self.pending, self.free = [], set()
        self.stall_level = 0
        self.p = start
        self._set_state("COMPLETE_LINE_DEMONSTRATION", now, line=L)
        return [{"type": "progress"},
                self._say(now, "repeat_line", [self.coach.part("many_slips") if self.coach else ("phrase", "ok_listen"),
                                               ("span", start, end), self._c("your_turn", "now_you_try")])]

    def _vet_ops(self, ops: list, batch: list[str]) -> list:
        """MYNAH's strict check on the aligner's matches. The aligner's loose similarity lets
        'ओर' pass for 'और', 'है' for 'हैं' and 'flowers' for 'flower'; a teacher would not. Such a
        match becomes a substitution, which is then judged sure (a misreading) or not sure (maybe the
        speech model): see _maybe_misheard. Forms already accepted after a re-check stay accepted."""
        if not self.cfg.strict_words:
            return ops
        out = []
        for op in ops:
            if op[0] == "match" and len(op[1]) == 1 and len(op[2]) == 1:
                t, w = batch[op[1][0]], self.words[op[2][0]]
                if (t not in w.aliases and t not in self.accepted.get(w.norm, ())
                        and diff_kind(t, w.norm) in ("nasal", "other")):
                    out.append(("sub", op[1][0], op[2][0], min(op[3], 0.84)))
                    continue
            elif op[0] == "sub" and batch[op[1]] in self.accepted.get(self.words[op[2]].norm, ()):
                out.append(("match", [op[1]], [op[2]], 0.9))
                continue
            out.append(op)
        return out

    def _wsim(self, t: str, j: int) -> float:
        """How much a heard token counts as word j (practice steps): strict like _vet_ops."""
        w = self.words[j]
        if t in w.aliases or t in self.accepted.get(w.norm, ()):
            return 1.0
        s = similarity(t, w.norm)
        if self.cfg.strict_words and s >= self.cfg.align.match_thr and diff_kind(t, w.norm) in ("nasal", "other"):
            return 0.84
        return s

    def _thr(self, j: int) -> float:
        a = self.cfg.align
        return a.short_match_thr if len(self.words[j].loose) <= a.short_len else a.match_thr

    def _judge_unsure(self, j: int, heard: str, sim: float, now: float) -> None:
        """A word heard close to right (maybe the speech model, maybe the child). First time: one
        re-check, never a mistake. Heard the same way again: accept it, flag it for the teacher, and
        MYNAH says the word once at the end of the line (a light touch, not a drill)."""
        if self.cfg.recheck_unsure and j not in self.rechecked:
            self.rechecked.add(j)
            self.unsure_heard[j] = heard
            self.unsure_now.add(j)
            self.line_errors.add(j)
            return
        self._mark(j, READ)
        self._unsure(j, heard, sim, now)
        if self.cfg.strict_words:
            self.accepted.setdefault(self.words[j].norm, set()).add(heard)
            if self.coach and heard != self.words[j].norm and j not in self.model_now:
                self.model_now.append(j)

    def _maybe_misheard(self, heard: str, j: int, sim: float) -> bool:
        """Only the confusions a speech model really makes (ट/त, ख/क, ी/ि, nasal marks). A changed
        consonant ("मिलते" for "खिलते") or ending ("खिलता" for "खिलते") is a real misreading."""
        if sim >= self.cfg.align.match_thr:
            return False
        return sounds_same(heard, self.words[j].norm)

    def _move_on(self, errs: list[int], now: float) -> list[dict]:
        """Tried enough on this line: keep going, and practise the missed words at the end."""
        L = self.line
        sure = [w for w in errs if w not in self.unsure_now]
        for w in errs:
            if w in self.unsure_now:  # heard close to right every time: a teacher can check it
                self._mark(w, READ)
                self._unsure(w, "(close, not clear)", 0.0, now)
            else:
                self._mark(w, PRACTISE)
                if w not in self.missed:
                    self.missed.append(w)
        self.unsure_now.clear()
        self.line_hard_words.setdefault(L, set()).update(sure)
        start, end = self._line_range(L)
        for j in range(start, end):
            if self.status[j] == TODO:
                self.status[j] = PRACTISE if j in sure else READ
        self._log(now, "move_on", line=L, words=sure)
        self.completed_lines.append(L)
        self._set_state("LINE_COMPLETED", now, line=L)
        self._next_line(now)
        self._line_outcome(True)
        acts = [{"type": "progress"}]
        if sure:
            acts.append(self._say(now, "move_on", [self._c("move_on", "practise_later")]))
        if self.round_over:
            self.round_over = False
            return acts + self._finish_actions
        return acts + self._echo_next(now)

    def _begin_end_practice(self, now: float) -> list[dict]:
        """'These words were tricky. Let's practise them one by one.' Then the text again."""
        self.phase = "end_practice"
        self.missed_first_round = list(self.missed)
        self.line = self.n_lines - 1  # practice belongs to no line: never 'leave this line'
        self.mode = "drill"
        self.drill = list(self.missed)
        self.drill_heard = []
        self.silent_count = 0
        self.p = self.drill[0]
        w = self.drill[0]
        self._set_state("END_PRACTICE", now, words=self.drill)
        self._log(now, "end_practice", words=self.drill)
        parts = [("phrase", "tricky_words")] + [("span", j, j + 1) for j in self.drill] + [
            ("phrase", "one_by_one"), ("span", w, w + 1)]
        return [{"type": "progress"}, self._say(now, "end_practice", parts, word=w)]

    def _end_practice_next(self, now: float, praise: bool) -> list[dict]:
        """The next practice word, or (all done) read the whole text again, line by line."""
        self.drill.pop(0)
        self.drill_heard = []
        self.silent_count = 0
        if self.drill:
            nxt = self.drill[0]
            self.p = nxt
            self._set_state("END_PRACTICE", now, word=nxt)
            lead = self._c("word_ok", "word_ok") if praise else self._c("chunk_skip", "next_word")
            return [{"type": "progress"}, self._say(now, "fix_next", [lead, ("span", nxt, nxt + 1)], word=nxt)]
        # round 2: the whole text again, from the top
        self.phase = "reading"
        self.round = 2
        self.missed = []
        self.mode = "read"
        self.repeat = False
        self.line = 0
        self.p = 0
        self.line_errors.clear()
        self.free.clear()
        self.line_tries.clear()
        self.rechecked.clear()
        self.status = [TODO] * self.N
        self.completed_lines = []
        self.stall_level = 0
        self.milestones.clear()
        self.clean_streak = 0
        self._set_state("CHILD_READING", now, round=2)
        self._log(now, "read_again")
        acts = [{"type": "progress"}, self._say(now, "read_again", [self._c("word_ok", "word_ok") if praise else ("phrase", "next_word"),
                                                                    ("phrase", "read_again")])]
        return acts + self._echo_next(now)

    # ----- understanding the child (backend/understand.py) -------------------------
    def _converse(self, heard: str, now: float) -> list[dict]:
        """Off-text speech: ask the understanding layer what the child meant. The caller answers
        with respond(); until then MYNAH waits (no stall prompts)."""
        if self.awaiting or now - self.last_converse < 4.0:
            return []  # the rest of the same thought ("...it's too hard"): already being answered
        self.last_converse = now
        self.awaiting = True
        self.awaiting_since = now
        start, end = self._line_range(self.line)
        tries = self.line_tries.get(self.line, 0)
        ctx = {"language": self.text.language, "line": self.text.lines[min(self.line, self.n_lines - 1)],
               "word": self.words[min(self.p, self.N - 1)].display, "mode": self.mode, "tries_on_line": tries,
               "recent_replies": self.recent_replies[-3:]}
        self._log(now, "converse", heard=heard)
        return [{"type": "converse", "heard": heard, "context": ctx}]

    def respond(self, res: dict | None, heard: str, now: float) -> list[dict]:
        """Act on what the child meant: a warm reply, then the right kind of help."""
        self.awaiting = False
        if self.done or self.paused:
            return []
        if not res:  # nothing understood: it was unclear audio
            return self._uncertain(now, word=self.drill[0] if self.mode == "drill" and self.drill else None)
        intent, strategy = res["intent"], res["strategy"]
        self.understood.append({"heard": heard, "intent": intent, "strategy": strategy})
        self._log(now, "understood", intent=intent, strategy=strategy, source=res.get("source"))
        reply = res.get("reply")
        if reply and reply not in self.recent_replies:
            lead = [("text", reply)]
            self.recent_replies = (self.recent_replies + [reply])[-5:]
        elif res.get("coach") or reply:  # no model reply, or the model repeated itself: a varied wording
            sit = res.get("coach") or {"let_child_read": "go_ahead", "break": "take_break",
                                       "repeat_line": "sure_listen"}.get(strategy, "comfort")
            lead = [self._c(sit, res.get("phrase", "comfort"))]
        else:
            lead = [("phrase", res.get("phrase", "comfort"))]
        start, end = self._line_range(self.line)
        if strategy == "let_child_read" or intent == "ready_to_read":
            return self._let_child_read(now, lead)
        if self.mode == "drill" and self.drill:  # practising one word: just help with that word
            w = self.drill[0]
            if strategy == "break":
                return self._take_break(now, lead)
            return [self._say(now, "understood", lead + [("span", w, w + 1)], word=w, intent=intent)]
        if self.mode == "chunk" and self.chunks:
            if strategy == "break":
                return self._take_break(now, lead)
            a, b = self.chunks[0]
            return [self._say(now, "understood", lead + [("span", a, b)], chunk=[a, b], intent=intent)]
        if strategy == "word_by_word":
            if self.line in self.scaffolded:  # already went word by word: read it together instead
                return self._do_command("again", now, lead)
            return self._start_chunks(now, lead)
        if strategy == "repeat_line":
            return self._do_command("again", now, lead)
        if strategy == "next_word":
            self._prompted(self.p, self.p + 1)
            return [{"type": "progress"}, self._say(now, "understood", lead + [("span", self.p, self.p + 1)], intent=intent)]
        if strategy == "break":
            return self._take_break(now, lead)
        if strategy == "skip_line":
            return self._do_command("next", now, lead)
        if strategy == "ask_to_read_again":
            return [self._say(now, "understood", lead, intent=intent)]
        # answer_then_continue / continue
        return [self._say(now, "understood", lead + ([self._c("your_turn", "now_you_try")] if strategy == "answer_then_continue" else []),
                          intent=intent)]

    def _let_child_read(self, now: float, lead: list) -> list[dict]:
        """"I've got it, can I say the whole thing?" Yes: MYNAH stops helping and listens.

        Word by word or after a correction: the child reads the line from its start. Fixing an
        earlier slip: back to where they had stopped. Practising tricky words at the end: on to
        reading the whole text again."""
        L = self.line
        start, end = self._line_range(L)
        self._log(now, "let_child_read", mode=self.mode)
        if self.mode == "drill" and self.phase == "end_practice" and self.drill:
            self.drill = self.drill[:1]
            acts = self._end_practice_next(now, praise=True)  # straight to reading it all again
            for a in acts:
                if a.get("type") == "say" and a.get("kind") == "read_again":
                    a["parts"] = lead + a["parts"][1:]
            return acts
        if self.mode == "chunk" and self.fix_resume is not None:
            self.chunks = []
            L, p = self.fix_resume
            self.fix_resume = None
            self.line, self.p = L, p
        else:
            self.p = start
        self.mode = "read"
        self.chunks, self.drill = [], []
        self.chunk_try, self.chunk_hold = 0, None
        self.repeat = self.line in self.scaffolded or self.line_tries.get(self.line, 0) > 0
        self.line_errors = {j for j in self.line_errors if j < self.p}
        self.pending, self.free = [], set()
        self.stall_level = 0
        self.silent_count = 0
        if self.cfg.line_attempts and self.line in self.scaffolded:
            self.line_tries[self.line] = max(self.line_tries.get(self.line, 0), self.cfg.line_attempts - 2)
        self._set_state("CHILD_READING", now, line=self.line, child_led=True)
        return [{"type": "progress"}, self._say(now, "go_ahead", lead)]

    # ----- word by word, then build back up (scaffolding) ---------------------------
    def _chunk_plan(self, start: int, end: int) -> list[tuple[int, int]]:
        """Small steps, then halves for long lines; the whole line comes last, read normally.

        Up to 6 words: one word at a time, except that tiny words ("the", "a", "से") go with the
        next word (said alone, speech models mishear them). Longer lines go two words at a time."""
        n = end - start
        steps = self._word_steps(start, end, 1 if n <= 6 else 2)
        if n >= 5:
            mid = start + (n + 1) // 2
            steps += [(start, mid), (mid, end)]
        return steps

    def _word_steps(self, start: int, end: int, size: int) -> list[tuple[int, int]]:
        steps, j = [], start
        while j < end:
            k = min(end, j + size)
            while k < end and all(self.words[x].short and len(self.words[x].loose) <= 3 for x in range(j, k)):
                k += 1  # a step of only tiny words: add the next word
            if end - k == 1 and self.words[end - 1].short and len(self.words[end - 1].loose) <= 3:
                k = end  # don't leave a tiny word alone at the end
            steps.append((j, k))
            j = k
        return steps

    def _start_chunks(self, now: float, lead: list) -> list[dict]:
        L = self.line
        start, end = self._line_range(L)
        self.scaffolded.add(L)
        self.chunks = self._chunk_plan(start, end)
        n = end - start
        mid = start + (n + 1) // 2
        self.chunk_halves = {(start, mid), (mid, end)} if n >= 5 else set()
        self.chunk_try = 0
        self.chunk_rechecked = False
        self.line_had_help.add(L)
        self.silent_count = 0
        self.mode = "chunk"
        self.drill = []
        self.pending = []
        self.free.clear()
        self.line_errors.clear()
        self.p = start
        a, b = self.chunks[0]
        self._set_state("WORD_BY_WORD", now, line=L)
        self._log(now, "word_by_word", line=L, steps=len(self.chunks))
        return [{"type": "progress"},
                self._say(now, "word_by_word", lead + [("phrase", "one_word"), ("span", a, b)], chunk=[a, b])]

    def _chunk_check(self, tokens: list[str], a: int, b: int) -> tuple[list[int], list[int], list[int]]:
        """Match every word of a practice step, in order: (got, not sure, missing).

        Each word needs its own token: "फूल मिलते हैं" does not pass "फूल खिलते हैं" just because
        two of the three words are there. A token the speech model may have misheard (ट/त, ख/क,
        a nasal mark) is 'not sure' rather than wrong."""
        got, unsure, ti = [], [], 0
        j = a
        while j < b:
            # one token for two or three words, as the speech model sometimes writes them ("निनाके")
            joined = next(((k, span) for span in (3, 2) if j + span <= b for k in range(ti, len(tokens))
                           if len(tokens[k]) > 3 and (similarity(tokens[k], "".join(self.words[x].norm for x in range(j, j + span)))
                                                      >= self.cfg.align.good_sim
                                                      or sounds_same(tokens[k], "".join(self.words[x].norm for x in range(j, j + span))))),
                          None)
            if joined:
                k, span = joined
                exact = similarity(tokens[k], "".join(self.words[x].norm for x in range(j, j + span))) >= self.cfg.align.good_sim
                (got if exact else unsure).extend(range(j, j + span))
                ti, j = k + 1, j + span
                continue
            for k in range(ti, len(tokens)):
                t = tokens[k]
                if self._wsim(t, j) >= self._thr(j):
                    got.append(j)
                    ti = k + 1
                    break
                if self.cfg.confident_only and sounds_same(t, self.words[j].norm):
                    unsure.append(j)
                    ti = k + 1
                    break
            j += 1
        missing = [j for j in range(a, b) if j not in got and j not in unsure]
        return got, unsure, missing

    def _chunk_reach(self, tokens: list[str], a: int) -> int:
        """How far the child read correctly, in order, from word a (the step's first word).

        Words the child re-read before a are skipped over; the first wrong or missing word stops
        the count. A word the speech model may have misheard (sound-alike) still counts: it is
        judged properly once the reading is followed."""
        al = align(tokens, self.words, a, self.cfg.align)
        k = a
        self._reach_slip = False
        for op in self._vet_ops(al.ops, tokens):
            kind = op[0]
            if kind == "ins":
                continue
            if kind == "match":
                if max(op[2]) < k:
                    continue  # re-reading words before the step
                if min(op[2]) <= k:
                    k = max(op[2]) + 1
                    continue
                break
            idx = op[2] if kind == "sub" else op[1]
            if idx < k:
                continue
            if (kind == "sub" and idx == k and self.cfg.confident_only
                    and self._maybe_misheard(tokens[op[1]], idx, min(op[3], 0.84))):
                k += 1
                continue
            self._reach_slip = kind == "sub"  # stopped by a word read wrong, not by stopping
            break
        return k

    def _read_ahead(self, tokens: list[str], a: int, b: int, reach: int, now: float) -> list[dict]:
        """In word-by-word mode the child said more than the step: adapt to what they read.

        Up to the end of the line (or past it): word by word is over. The words are followed as
        normal reading, so the line finishes, a slip is corrected, and the child is followed into
        the next lines. Part of the way: the steps they covered are done, and word by word
        carries on from the word where they stopped."""
        L = self.line
        start, end = self._line_range(L)
        self._log(now, "read_ahead", frm=a, to=reach, heard=" ".join(tokens))
        self.counts["attempts"] += 1
        self.silent_count = 0
        self.chunk_try = 0
        self.chunk_rechecked = False
        if reach >= end:
            self.mode = "read"
            self.chunks = []
            self.repeat = True  # read right after struggling: a comeback cheer at the line end
            self.p = a
            self.stall_level = 0
            self.free = set(range(a, b))  # MYNAH just said these
            self.line_errors = set()
            self.pending = []
            if self.cfg.line_attempts:
                self.line_tries[L] = max(self.line_tries.get(L, 0), self.cfg.line_attempts - 2)
            self._set_state("CHILD_READING", now, line=L, read_ahead=a)
            return self._read(tokens, now)
        for j in range(a, reach):
            self._mark(j, HELPED)
        # the rest of the plan, rebuilt from the word where the child stopped
        size = 1 if end - start <= 6 else 2
        self.chunks = self._word_steps(reach, end, size) + [h for h in sorted(self.chunk_halves) if h[1] > reach]
        nxt = self.chunks[0]
        self.p = nxt[0]
        if self._reach_slip:  # they read on and then misread a word: "Almost! Listen:" and that word
            lead = self.coach.part("slip_1") if self.coach else ("phrase", "try_again")
        else:
            lead = self._c("word_ok", "word_ok")
        return [{"type": "progress"}, self._say(now, "chunk", [lead, ("span", *nxt)], chunk=list(nxt))]

    def _chunk_attempt(self, tokens: list[str], now: float, final: bool = False) -> list[dict]:
        a, b = self.chunks[0]
        if self.cfg.strict_words:
            if self.chunk_hold and now - self.chunk_hold["at"] <= self.cfg.chunk_join_s + 1.0:
                tokens = self.chunk_hold["tokens"] + tokens  # the rest of a step said in two breaths
            self.chunk_hold = None
            if self.cfg.follow_ahead and self.fix_resume is None and not self.fragment:
                reach = self._chunk_reach(tokens, a)
                if reach > b:  # the child said more than this step: follow them, not the plan
                    return self._read_ahead(tokens, a, b, reach, now)
            got, unsure, missing = self._chunk_check(tokens, a, b)
            # a long step may lose one tiny word ("the", "है") to the speech model; nothing else
            ok = not missing or (b - a >= 3 and len(missing) == 1 and self.words[missing[0]].short)
            hit = len(got) + len(unsure)
            if not ok and self.fragment:
                return []  # said while MYNAH was talking (answering her last turn): not this step
            if not ok and not final and hit and min(missing) > max(got + unsure):
                # the first words, then a pause: wait a moment for the rest before judging
                self.chunk_hold = {"tokens": tokens, "at": now}
                return []
        else:
            want = self.words[a:b]
            thr = self.cfg.align.match_thr
            hit = sum(1 for w in want if any((t in w.aliases) or similarity(t, w.norm) >= thr
                                             or similarity(t, w.loose) >= thr or sounds_same(t, w.norm) for t in tokens))
            ok, unsure, missing = hit >= (1 if b - a == 1 else max(1, round(0.7 * (b - a)))), [], []
        talk = len(tokens) >= 2 and hit == 0 or (self.cfg.strict_words and len(tokens) >= 4 and hit / len(tokens) < 0.4)
        if not ok and talk and self.cfg.converse:
            return self._converse(" ".join(tokens), now)  # talking, not repeating
        self.counts["attempts"] += 1
        self.silent_count = 0
        if ok and unsure and not self.chunk_rechecked:
            self.chunk_rechecked = True  # not sure it was right: hear it once more (not a try)
            self._log(now, "chunk_recheck", words=unsure, heard=" ".join(tokens))
            return [self._say(now, "chunk", [self._c("recheck", "say_word_again"), ("span", a, b)], chunk=[a, b])]
        if ok:
            for j in range(a, b):
                self._mark(j, HELPED)
                if self.fix_resume is not None and j in self.missed:
                    self.missed.remove(j)  # fixed on the spot: no need to practise it at the end
            for j in unsure:
                self._unsure(j, " ".join(tokens), 0.0, now)
            return self._next_chunk(now, praise=True)
        self.chunk_try += 1
        self._log(now, "chunk_miss", frm=a, to=b, missing=missing, heard=" ".join(tokens))
        if self.chunk_try >= self.cfg.chunk_tries:
            if self.cfg.strict_words:  # not said right: it goes on the list to practise at the end
                for j in missing + unsure:
                    self._mark(j, PRACTISE)
                    if self.cfg.end_practice and self.round == 1 and j not in self.missed:
                        self.missed.append(j)
                self.line_hard_words.setdefault(self.line, set()).update(missing)
            return self._next_chunk(now, praise=False)  # say it and go on: no getting stuck on a step
        lead = [self.coach.part("chunk_retry")] if self.coach else []
        return [self._say(now, "chunk", lead + [("span", a, b)], chunk=[a, b])]

    def _next_chunk(self, now: float, praise: bool) -> list[dict]:
        self.chunks.pop(0)
        self.chunk_try = 0
        self.chunk_rechecked = False
        self.chunk_hold = None
        lead = [self._c("word_ok", "word_ok")] if praise else [self._c("chunk_skip", "next_word")]
        if self.chunks:
            a, b = self.chunks[0]
            self.p = a
            if b - a > 1 and self.fix_resume is None:  # building back up: words together
                lead = lead + [("phrase", "together")]
            return [{"type": "progress"}, self._say(now, "chunk", lead + [("span", a, b)], chunk=[a, b])]
        if self.fix_resume is not None:  # the earlier slips are fixed: back to where the child stopped
            return self._resume_after_fixups(now, lead)
        # every step done: the whole line, read normally (a couple more tries, then move on)
        L = self.line
        start, end = self._line_range(L)
        self.mode = "read"
        self.repeat = True
        self.p = start
        self.stall_level = 0
        if self.cfg.line_attempts:
            self.line_tries[L] = max(0, self.cfg.line_attempts - 2)
        self._set_state("COMPLETE_LINE_DEMONSTRATION", now, line=L)
        return [{"type": "progress"},
                self._say(now, "repeat_line", lead + [("phrase", "whole_line_now"), ("span", start, end), self._c("your_turn", "now_you_try")])]

    def _unsure(self, j: int, heard: str, sim: float, now: float) -> None:
        self._log(now, "unsure", word=j, heard=heard, sim=round(sim, 2))
        self.review.append({"line": self.words[j].line + 1, "word": self.words[j].display.strip(",.!?;:।"),
                            "heard": heard, "similarity": round(sim, 2)})

    # ----- voice commands -------------------------------------------------------
    def _command(self, tokens: list[str]) -> str | None:
        if len(tokens) > 3:
            return None
        joined = " ".join(tokens)
        line_words = {self.words[j].norm for j in range(*self._line_range(self.line))}
        if all(t in line_words for t in tokens):
            return None  # the child is reading, not commanding
        for cmd, vocab in _COMMANDS.items():
            if joined in vocab or (len(tokens) == 1 and tokens[0] in vocab):
                return cmd
        return None

    def _do_command(self, cmd: str, now: float, lead: list | None = None) -> list[dict]:
        self.commands.append(cmd)
        self._log(now, "command", cmd=cmd)
        start, end = self._line_range(self.line)
        if cmd == "help":  # the next words, straight away
            if self.mode == "drill":
                w = self.drill[0]
                return [self._say(now, "fix_again", [("span", w, w + 1)], word=w)]
            self.stall_level = 0
            return self._stall(now)
        if cmd == "again":  # MYNAH reads the line, the child reads it again
            self.mode, self.drill, self.repeat = "read", [], True
            self.line_errors.clear()
            self.pending, self.free = [], set()
            self.p = start
            self._set_state("COMPLETE_LINE_DEMONSTRATION", now, line=self.line)
            return [{"type": "progress"},
                    self._say(now, "repeat_line", (lead or [("phrase", "ok_listen")]) + [("span", start, end), self._c("your_turn", "now_you_try")])]
        if cmd == "next":  # the child chose to move on: not a failure, just left for later
            L = self.line
            for j in range(start, end):
                if self.status[j] == TODO:
                    self.status[j] = SKIPPED
            self.skipped_lines.append(L)
            self._line_outcome(True)
            self._next_line(now)
            acts = [{"type": "progress"}]
            if self.round_over:
                self.round_over = False
                return acts + self._finish_actions
            self._set_state("CHILD_READING", now)
            return acts + [self._say(now, "next_line", lead or [self._c("next_line", "next_line")])] + self._echo_next(now)
        return []

    def _voice_resume(self, now: float) -> list[dict]:
        self.resume(now)
        self.commands.append("resume")
        return [self._say(now, "resume", [("phrase", "welcome_back")]), {"type": "resume"}]

    def _drill_attempt(self, tokens: list[str], now: float) -> list[dict]:
        w = self.drill[0]
        target = self.words[w]
        sims = [self._wsim(t, w) for t in tokens]
        best = max(sims)
        thr = self.cfg.align.short_match_thr if len(target.loose) <= self.cfg.align.short_len else self.cfg.align.match_thr
        # the same close-sounding form, heard again and again, is how the speech model hears this
        # child say the word ("aunt" for "ant"), not a reading error; a different word never passes
        if len(tokens) == 1 and best >= 0.6 and (not self.cfg.confident_only or sounds_same(tokens[0], target.norm)):
            self.drill_heard.append(tokens[0])
            if self.drill_heard[-3:] == [tokens[0]] * 3:
                self._log(now, "accepted_as_heard", word=w, heard=tokens[0])
                best = thr
        if best >= thr:
            self.counts["attempts"] += 1
            self.counts["practised"] += 1
            self.drill_heard = []
            self.silent_count = 0
            self._log(now, "drill_ok", word=w)
            if self.phase == "end_practice":
                return self._end_practice_next(now, praise=True)
            self.drill.pop(0)
            if self.drill:
                nxt = self.drill[0]
                self.p = nxt
                self._set_state("INDIVIDUAL_WORD_CORRECTION", now, word=nxt)
                return [{"type": "progress"},
                        self._say(now, "fix_next", [self._c("word_ok", "word_ok"), ("span", nxt, nxt + 1)], word=nxt)]
            # every word recognised: the complete original line, then the child reads it again
            start, end = self._line_range(self.line)
            self.mode = "read"
            self.repeat = True
            self.line_errors.clear()
            self.stall_level = 0
            self.p = start
            self._set_state("COMPLETE_LINE_DEMONSTRATION", now, line=self.line)
            return [{"type": "progress"},
                    self._say(now, "repeat_line", [self._c("word_ok", "word_ok"), ("span", start, end), ("phrase", "say_line")])]
        if self.fragment or (len(tokens) >= 2 and best < self.cfg.chatter_sim):
            self._log(now, "uncertain", text=" ".join(tokens))
            if self.fragment:
                return []
            if self.cfg.converse:
                return self._converse(" ".join(tokens), now)
            return self._uncertain(now, word=w)
        self.counts["attempts"] += 1
        self._log(now, "drill_miss", word=w, heard=" ".join(tokens))
        self.drill_tries[w] = self.drill_tries.get(w, 0) + 1
        if self.phase == "end_practice":
            if self.cfg.drill_max and self.drill_tries[w] >= self.cfg.drill_max:
                return self._end_practice_next(now, praise=False)
            return [self._say(now, "fix_again", [("span", w, w + 1)], word=w)]
        acts = self._add_mistakes(1, now)
        if acts is not None:
            return acts
        return [self._say(now, "fix_again", [("span", w, w + 1)], word=w)]  # the word alone, again

    def _add_mistakes(self, n: int, now: float) -> list[dict] | None:
        """Count confirmed mistakes on the current line; past the limit, leave the line."""
        L = self.line
        self.mistakes[L] = self.mistakes.get(L, 0) + n
        if self.mistakes[L] > self.cfg.max_line_mistakes:
            return self._skip_line(now)
        return None

    def _skip_line(self, now: float) -> list[dict]:
        L = self.line
        start, end = self._line_range(L)
        self.counts["skips"] += 1
        self.skipped_lines.append(L)
        self._line_outcome(True)
        self._set_state("LINE_SKIPPED", now, line=L, mistakes=self.mistakes.get(L, 0))
        for j in range(start, end):
            if self.status[j] == TODO:
                self.status[j] = SKIPPED
        self._next_line(now)
        # exactly: "That's okay! Leave this line. We should move on."
        acts = [{"type": "progress"}, self._say(now, "skip_line", [("phrase", "skip_line")])]
        if self.round_over:
            self.round_over = False
            acts += self._finish_actions
        return acts

    # ----- Buddy speaking -------------------------------------------------------
    def _praise(self, now: float, key: str) -> dict:
        self.counts["praise"] += 1
        self._log(now, "praise", phrase=key)
        return self._say(now, "praise", [("phrase", key)])

    def _finish(self, now: float) -> list[dict]:
        self.done = True
        self._set_state("SESSION_COMPLETED", now, skipped=self.skipped_lines)
        self._log(now, "finish", skipped=self.skipped_lines)
        if self.coach:  # a finish that fits the reading: proud of a smooth read, proud of the effort
            struggled = len(self.missed_first_round) + len(self.skipped_lines) + sum(self.recent)
            sit = "finish_star" if struggled <= 1 else "finish_effort"
            if sit == "finish_star" and self.fast_lines >= max(2, self.n_lines // 2):
                sit = "finish_fast"  # quick and right, most of the way
            parts = [self.coach.part(sit)]
        else:
            parts = [("phrase", "finish")]
        if self.skipped_lines:
            parts.append(("phrase", "missed_lines"))
            parts += [("span", *self._line_range(L)) for L in self.skipped_lines]
        return [self._say(now, "finish", parts), {"type": "summary", "summary": self.summary(now)}]

    def _say(self, now: float, kind: str, parts: list, **extra) -> dict:
        self.tutor_busy = True
        self.tutor_busy_since = now
        self.tutor_spans.append([now, None])
        self._talk_log.append(self.tutor_spans[-1])
        return {"type": "say", "kind": kind, "parts": parts, **extra}

    # ----- helpers --------------------------------------------------------------
    def _phrase_end(self, p: int) -> int:
        """End of a meaningful phrase from p: up to prompt_words words, stopping after a comma."""
        end = self._line_range(self.line)[1]
        stop = p
        while stop < end and stop - p < self.cfg.prompt_words:
            stop += 1
            if self.words[stop - 1].display.rstrip()[-1:] in ",;:—":
                break
        return max(stop, p + 1)

    def _prompted(self, a: int, b: int) -> None:
        for j in range(a, b):
            self.free.add(j)
            self._mark(j, HELPED)

    def _set_state(self, state: str, now: float, **data) -> None:
        self.state = state
        self._log(now, "state", state=state, **data)

    def _line_range(self, L: int) -> tuple[int, int]:
        return self.text.line_range(min(L, self.n_lines - 1))

    def _errors_in_line(self) -> set[int]:
        start, end = self._line_range(self.line)
        return {j for j in self.line_errors if start <= j < end}

    def _mark(self, j: int, st: str) -> None:
        if _RANK[st] > _RANK[self.status[j]]:
            self.status[j] = st

    def _log(self, now: float, event: str, **data) -> None:
        self.log.append({"t": round(now - self.started_at, 3), "event": event, **data})

    def snapshot(self) -> dict:
        return {"pointer": self.p, "status": self.status, "done": self.done, "paused": self.paused,
                "mode": self.mode, "state": self.state,
                "target": self.drill[0] if self.mode == "drill" and self.drill else None,
                "chunk": list(self.chunks[0]) if self.mode == "chunk" and self.chunks else None,
                "line": min(self.line, self.n_lines - 1), "repeat_line": self.mode == "read" and self.repeat}

    def summary(self, now: float) -> dict:
        def clean(j):
            return self.words[j].display.strip(",.!?;:।")
        practise, practise_idx, seen = [], [], set()
        for j, st in [(j, PRACTISE) for j in self.missed_first_round] + list(enumerate(self.status)):
            if st == PRACTISE and self.words[j].norm not in seen:
                seen.add(self.words[j].norm)
                practise.append(clean(j))
                practise_idx.append(j)
        elapsed = max(1.0, now - self.started_at)
        read_alone = sum(1 for st in self.status if st == READ)
        helped = sum(1 for st in self.status if st in (HELPED, PRACTISE))
        return {
            "words_total": self.N,
            "words_read": read_alone,
            "words_helped": helped,
            "words_to_practise": practise,
            "practise_idx": practise_idx,
            "missed_first_round": [clean(j) for j in self.missed_first_round],
            "missed_after_practice": [clean(j) for j in self.missed],
            "rounds": self.round,
            "understood": self.understood,
            "words_practised": self.counts["practised"],
            "correction_attempts": self.counts["attempts"],
            "lines_total": self.n_lines,
            "lines_completed": len(self.completed_lines),
            "lines_skipped": [{"line": L + 1, "text": self.text.lines[L], "mistakes": self.mistakes.get(L, 0),
                               "words": [clean(j) for j in sorted(self.line_hard_words.get(L, ()))],
                               "reason": f"more than {self.cfg.max_line_mistakes} mistakes"}
                              for L in self.skipped_lines],
            "finished": self.done,
            "prompts": self.counts["prompts"],
            "corrections": self.counts["corrections"],
            "seconds": round(elapsed, 1),
            "words_per_minute": round(60 * (read_alone + helped) / elapsed, 1),
            # fluency, as ASER / NIPUN Bharat measure it: words read correctly (alone) per minute of reading
            "wcpm": round(60 * read_alone / max(1.0, self._reading_seconds(now)), 1),
            "review": self.review,
            "commands": self.commands,
        }

    def _reading_seconds(self, now: float) -> float:
        """Seconds the child spent reading: the session minus the time MYNAH was talking."""
        talk = sum((b if b is not None else now) - a for a, b in self._talk_log)
        return max(1.0, now - self.started_at - talk)
