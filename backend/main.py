"""FastAPI app: serves the web UI, the content library, cached tutor audio and the live session socket.

Browser --PCM16 16 kHz--> /ws/session --> Prisma v2.5 streaming STT
                                       <-- transcripts --> aligner + tutor rules
Browser <-- highlight state + Timbre audio clips to play --
"""
import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

import websockets  # noqa: E402
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from . import coach  # noqa: E402
from . import math_coach  # noqa: E402
from .math_demo import DemoChild  # noqa: E402
from .math_engine import MathEngine, fact_answer  # noqa: E402
from .math_puzzles import LEVELS as MATH_LEVELS, make_op  # noqa: E402
from .content import LANGUAGES, load_library  # noqa: E402
from .gnani import CACHE_DIR, StreamClock, usage  # noqa: E402
from . import voice  # noqa: E402
from .limits import RateLimiter, client_ip  # noqa: E402
from .phrases import PHRASES  # noqa: E402
from . import sim  # noqa: E402
from .tutor import TutorConfig, TutorEngine  # noqa: E402
from .understand import understand  # noqa: E402

log = logging.getLogger("tutor")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
DEMO_DIR = ROOT / "eval" / "testset"
SESSIONS_DIR = CACHE_DIR / "sessions"
# Privacy: nothing about a session is written to disk unless a tester opts in (consenting
# team members only). SAVE_SESSIONS keeps the transcript log; SAVE_AUDIO also keeps the audio.
SAVE_SESSIONS = os.environ.get("SAVE_SESSIONS", "0") == "1"
SAVE_AUDIO = SAVE_SESSIONS and os.environ.get("SAVE_AUDIO", "0") == "1"
PREFETCH = os.environ.get("PREFETCH", "1") == "1"
DEBUG_STT = os.environ.get("DEBUG_STT", "0") == "1"  # local debugging: log speech events and mic level
LOG_LATENCY = DEBUG_STT or os.environ.get("LOG_LATENCY", "0") == "1"  # maths: heard -> move / voice times
SPAN_SPEED = 0.9  # a little slower for young readers
WORD_SPEED = 0.85  # a single practice word, said slowly and clearly

app = FastAPI(title="MYNAH: voice reading tutor")
library = load_library()
speech = voice.Speech()
tts = speech.gnani  # the Gnani client (offline test counters live here)
limiter = RateLimiter()
MAX_SESSIONS = int(os.environ.get("MAX_SESSIONS", "12"))  # live sessions at once (credits)
MAX_SESSIONS_PER_IP = int(os.environ.get("MAX_SESSIONS_PER_IP", "2"))
MAX_SESSION_S = float(os.environ.get("MAX_SESSION_S", "900"))  # 15 minutes, then the session ends
CAP_WARN_S = 30.0  # the maths game says a warm goodbye this long before the cap
live_sessions: dict[str, "BaseSession"] = {}


def span_text(text, a: int, b: int) -> str:
    return " ".join(w.display for w in text.words[a:b]).strip(" ,;:")


async def clip_for(part, text) -> dict:
    """One clip of MYNAH speaking. With no key and no cached audio the browser speaks it."""
    lang = text.language
    span = None
    pitch, temp = 0.0, None
    if part[0] == "coach":  # the coach's varied line, in the tone of the moment
        words = coach.line_text(lang, part[1], part[2])
        speed, pitch, temp = coach.tone_of(part[1])
    elif part[0] == "phrase":
        words, speed = PHRASES[lang][part[1]], 1.0
    elif part[0] == "title":
        words, speed = text.title, SPAN_SPEED
    elif part[0] == "text":  # a reply MYNAH composed for this child (understanding layer)
        words, speed = part[1], 1.0
    else:
        words = span_text(text, part[1], part[2])
        speed = WORD_SPEED if part[2] - part[1] == 1 else SPAN_SPEED
        span = [part[1], part[2]]
    name = await speech.get(words, lang, speed, pitch, temp)
    clip = {"url": f"/tts/{name}"} if name else {"speak": words, "lang": lang, "rate": speed, "pitch": pitch}
    clip["text"] = words
    if span:
        clip["span"] = span
    return clip


async def math_clips(part, engine) -> list[dict]:
    """MYNAH speaking one part of a maths line. With a speech key: the whole sentence, cached by its
    text. With no key: the same sentence if it was recorded, else joined from recorded pieces (the
    words before a number, the number, the words after); if any piece is missing, the browser says
    the whole sentence, so one sentence never mixes two voices."""
    lang = engine.lang
    pieces = engine.render(part)
    text = math_coach.text_of(pieces)
    sit = part[1] if part[0] == "m" else None
    pace, pitch, temp = math_coach.clip_tone("t", sit)
    live = voice.tts_provider() != "cache"
    whole = await (speech.get(text, lang, pace, pitch, temp) if live else _cached(text, lang, pace, pitch, temp))
    if whole:
        return [{"url": f"/tts/{whole}", "text": text}]
    if not live and len(pieces) > 1:
        clips = []
        for kind, v in pieces:
            if kind != "num" and not str(v).strip(" ,.।!?…"):
                continue
            name = await _cached(str(v), lang, *math_coach.clip_tone(kind, sit))
            if not name:
                clips = None
                break
            clips.append({"url": f"/tts/{name}", "text": str(v)})
        if clips:
            return clips
    return [{"speak": text, "lang": lang, "rate": pace, "pitch": pitch, "text": text}]


async def _cached(text: str, lang: str, pace: float, pitch: float = 0.0, temp=None) -> str | None:
    """A recorded clip of this text, or None. Never synthesises (no key, no credits)."""
    from .gnani import TTS_DIR
    sk = speech.sarvam_key(text, lang, pace, voice.SARVAM_VOICES.get(lang, "ritu_hi_kids"), pitch, temperature=temp)
    if (TTS_DIR / f"{sk}.mp3").exists():
        return f"{sk}.mp3"
    gk = voice.gnani.TTS.key(text, lang, pace)  # recorded with Gnani instead
    if (TTS_DIR / f"{gk}.mp3").exists():
        return f"{gk}.mp3"
    if speech.offline:
        return await speech.get(text, lang, pace, pitch, temp)
    return None


@app.get("/api/library")
def get_library():
    out = {lang: [] for lang in LANGUAGES}
    for t in sorted(library.values(), key=lambda t: t.level_order):  # youngest first
        demo = (DEMO_DIR / t.id / "demo.json").exists()  # the interactive demo child's plan
        out[t.language].append({"id": t.id, "title": t.title, "title_en": t.title_en,
                                "type": t.type, "grade": t.grade, "pre_primary": t.pre_primary,
                                "words": len(t.words), "demo": demo})
    return {"languages": LANGUAGES, "texts": out}


@app.get("/api/text/{text_id}")
def get_text(text_id: str):
    if text_id not in library:
        raise HTTPException(404)
    return library[text_id].public()


@app.get("/api/config")
def get_config():
    """Which voice providers are live (no keys are ever sent)."""
    return voice.describe()


@app.get("/api/listen/{text_id}")
async def listen(text_id: str, request: Request):
    """Audio for each line, so the child can hear the text read first."""
    if text_id not in library:
        raise HTTPException(404)
    limiter.guard("tts", request)
    t = library[text_id]
    clips = []
    for li, (a, b) in enumerate(t.line_words):
        c = await clip_for(("span", a, b), t)
        clips.append({**c, "line": li, "from": a, "to": b})
    return {"clips": clips}


DEMO_SPEED = 0.9  # the synthetic "child" (a TTS voice, never a real child)
# what the demo child says when it gets stuck, so the demo shows MYNAH understanding a child
DEMO_CHILD_LINES = {
    "dont_know": {"en-IN": "I don't know this word. It's too hard!",
                  "hi-IN": "मुझे ये शब्द नहीं आता, बहुत मुश्किल है!",
                  "gu-IN": "મને આ શબ્દ નથી આવડતો, બહુ અઘરું છે!"},
}


def _demo_plan(text_id: str) -> dict:
    """What the interactive demo child gets wrong: one substituted word and one mid-line stop
    (from the synthetic test set), so the demo shows word practice and a stall prompt."""
    f = DEMO_DIR / text_id / "demo.json"
    if text_id not in library or not f.exists():
        raise HTTPException(404)
    plan = {"mistake": None, "stall": None}
    for t in json.loads(f.read_text())["truth"]:
        if t["type"] == "sub":
            plan["mistake"] = {"word": t["word"], "said": t["said"], "line": library[text_id].words[t["word"]].line}
        elif t["type"] == "stall":
            plan["stall"] = {"word": t["word"], "line": library[text_id].words[t["word"]].line}
    return plan


@app.get("/api/word/{text_id}/{i}")
async def say_word(text_id: str, i: int, request: Request):
    """One word of a text, said slowly: parents who can't read hear the words to practise."""
    if text_id not in library or not (0 <= i < len(library[text_id].words)):
        raise HTTPException(404)
    limiter.guard("tts", request)
    return await clip_for(("span", i, i + 1), library[text_id])


@app.get("/api/demo/{text_id}/plan")
def demo_plan(text_id: str):
    return _demo_plan(text_id)


@app.get("/api/demo/{text_id}/say")
async def demo_say(text_id: str, request: Request, a: int = 0, b: int = 1, swap: int = -1, said: str = "",
                   line: str = ""):
    """16 kHz WAV of the demo child reading words a..b-1 (optionally with the planned wrong word).
    Only the text's own words and the plan's one wrong word can be spoken, so this endpoint
    cannot be used to synthesise arbitrary text on the team's credits."""
    if text_id not in library:
        raise HTTPException(404)
    t = library[text_id]
    if line:  # one of the demo child's fixed sentences
        if line not in DEMO_CHILD_LINES:
            raise HTTPException(400)
        limiter.guard("demo", request)
        name = await speech.child_wav(DEMO_CHILD_LINES[line][t.language], t.language, DEMO_SPEED)
        if name is None:
            raise HTTPException(404, "no demo audio")
        f = CACHE_DIR / "tts" / name
        if not f.exists() and tts.offline:
            f = tts.offline_dir / name
        return FileResponse(f, media_type="audio/wav", headers={"X-Said": "1"})
    if not (0 <= a < b <= len(t.words)):
        raise HTTPException(400)
    if said:
        m = _demo_plan(text_id)["mistake"]
        if not m or said != m["said"] or swap != m["word"]:
            raise HTTPException(400)
    limiter.guard("demo", request)
    words = [said if i == swap and said else t.words[i].display for i in range(a, b)]
    name = await speech.child_wav(" ".join(words), t.language, DEMO_SPEED)
    if name is None:  # no key and not cached: the page speaks the demo child itself
        raise HTTPException(404, "no demo audio")
    f = CACHE_DIR / "tts" / name
    if not f.exists() and tts.offline:
        f = tts.offline_dir / name
    return FileResponse(f, media_type="audio/wav")


@app.get("/api/phrase/{lang}/{key}")
async def phrase(lang: str, key: str, request: Request):
    """One of MYNAH's fixed phrases as a cached clip (e.g. the spoken hint on the reading page)."""
    if lang not in PHRASES or key not in PHRASES[lang]:
        raise HTTPException(404)
    limiter.guard("tts", request)
    name = await speech.get(PHRASES[lang][key], lang, 1.0)
    text = PHRASES[lang][key]
    return {"url": f"/tts/{name}", "text": text} if name else {"speak": text, "lang": lang, "rate": 1.0, "text": text}


@app.get("/api/maths/levels")
def maths_levels():
    """The five boards, easiest first, with MYNAH's name for each (in every language)."""
    return {"levels": [{"id": L.id, "grade": L.grade, "board": L.board, "cols": L.cols, "rows": L.rows, "lo": L.lo,
                        "hi": L.hi, "names": {lg: math_coach.LINES[lg][f"level_{L.id}"][0] for lg in math_coach.LINES}}
                       for L in MATH_LEVELS.values()]}


@app.get("/api/maths/say/{lang}/{what}")
async def maths_say(lang: str, what: str, request: Request, level: int = 1, n: int = 0, tag: str = "",
                    step: int = 0, times: int = 1):
    """One fixed maths line as clips: a level's name (tapping a level card) or a fact to practise
    ("27 + 5 = 32", computed here, never by a model)."""
    if lang not in math_coach.LINES:
        raise HTTPException(404)
    limiter.guard("tts", request)
    e = MathEngine(1, lang)
    if what == "level" and level in MATH_LEVELS:
        part = ("m", f"level_{level}", 0, {})
    elif what == "fact" and 0 <= n <= 200 and tag:
        try:
            op = make_op(tag, step, times) if tag in ("skip_n",) else make_op(tag, step)
        except ValueError:
            raise HTTPException(400)
        answer = int(fact_answer(n, op).split("=")[-1])
        part = ("m", "fact", 0, {"from": n, "op": op, "n": answer})
    else:
        raise HTTPException(404)
    return {"clips": await math_clips(part, e)}


@app.get("/api/usage")
def get_usage():
    return usage.data


@app.get("/tts/{name}")
def tts_file(name: str):
    if "/" in name or ".." in name:
        raise HTTPException(400)
    f = CACHE_DIR / "tts" / name
    if not f.exists() and tts.offline:
        f = tts.offline_dir / name  # placeholder clip (offline test mode only)
    if not f.exists():
        raise HTTPException(404)
    media = "audio/wav" if name.endswith(".wav") else "audio/mpeg"
    return FileResponse(f, media_type=media, headers={"Cache-Control": "public, max-age=31536000"})


if sim.SIM_ENABLED:
    from pydantic import BaseModel

    class Utterance(BaseModel):
        token: str
        text: str
        duration_s: float

    @app.post("/api/sim/utter")
    async def sim_utter(u: Utterance):
        """Test agents only: 'say' something into the session that holds this token."""
        s = sim.lookup(u.token)
        if s is None:
            raise HTTPException(404, "no live simulated session for this token")
        return await s.utter(u.text, u.duration_s)

    @app.get("/api/sim/record/{token}")
    def sim_record(token: str):
        r = sim.get_record(token)
        if r is None:
            raise HTTPException(404)
        return r


@app.get("/healthz")
def healthz():
    return JSONResponse({"ok": True, "texts": len(library), **voice.describe()})


class BaseSession:
    """What every live session shares: the socket, the listener (Sarvam, then Gnani, then the
    browser's own recognition), switching listener when one runs out of credit, the transcript
    reader, the clock ticker with the session cap, and the no-audio-stored rule."""

    def __init__(self, ws: WebSocket, language: str, mode: str):
        self.ws = ws
        # automated testing only (RB_SIM=1): the agent's token, from the rb_sim cookie
        self.sim_token = ws.cookies.get("rb_sim") if sim.SIM_ENABLED else None
        self.language = language
        self.mode = mode
        self.id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.t0 = time.monotonic()
        # who listens: Sarvam, Gnani, or (no key) the browser's own speech recognition
        self.provider = "sim" if self.sim_token else voice.stt_provider()
        self.ip = None
        self.stt = None
        self.clock = StreamClock()
        self.closed = False
        self.say_ids: dict[str, float] = {}
        self.audio = bytearray() if SAVE_AUDIO else None
        self.stt_events: list[dict] = []
        self.cap_warned = False
        self.live_upto = -1

    vad_silence_ms = 300

    def now(self) -> float:
        return time.monotonic() - self.t0

    async def send(self, msg: dict):
        if not self.closed:
            try:
                await self.ws.send_text(json.dumps(msg, ensure_ascii=False))
            except Exception:
                self.closed = True

    async def handle_actions(self, actions: list[dict]):  # pragma: no cover - each session has its own
        raise NotImplementedError

    async def on_partial(self, text: str, now: float):
        pass

    async def before_cap(self):
        """Called once, CAP_WARN_S before the session cap."""

    async def connect_stt(self):
        if self.sim_token:
            self.stt = sim.SimSTT(self.sim_token, self, self.vad_silence_ms)
            return
        self.stt = await voice.open_stream(self.provider, self.language, self.vad_silence_ms)

    async def switch_stt(self, reason: str) -> bool:
        """The listener is out of credit or keeps failing: carry on with the next one (Sarvam, then
        Gnani, then the browser's own recognition, which needs no key). The child keeps going."""
        old = self.provider
        new = voice.stt_provider()
        if new == old:
            return False
        try:
            if self.stt is not None:
                await self.stt.close()
        except Exception:
            pass
        self.provider = new
        try:
            await self.connect_stt()
        except Exception as exc:
            voice.mark_down(new, f"connect failed: {exc}")
            return await self.switch_stt(reason)
        log.warning("session %s: listening switched %s -> %s (%s)", self.id, old, new, reason[:120])
        await self.send({"type": "stt_switch", "stt": new, "from": old})
        return True

    async def stt_reader(self):
        fails = 0
        while not self.closed:
            began, heard = time.monotonic(), False
            try:
                async for raw in self.stt:
                    m = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
                    kind = m.get("type")
                    if DEBUG_STT:
                        log.info("stt %s %s", kind, m.get("text", ""))
                    if kind == "provider_down":  # out of credit: no point retrying this one
                        voice.mark_down(self.provider, m.get("message", ""))
                        break
                    if kind in ("speech_start", "partial", "transcript"):
                        heard = True
                    now = self.now()
                    if kind == "partial":  # word-by-word: light up the words as they are said
                        await self.on_partial(m.get("text", ""), now)
                        continue
                    self.live_upto = -1
                    self.stt_events.append({"t": round(now, 3), **{k: m.get(k) for k in
                                            ("type", "text", "latency", "audio_duration_ms", "message")}})
                    if kind == "speech_start":
                        acts = self.engine.on_speech_start(now)
                        await self.send({"type": "speech", "speaking": True})
                        if acts:  # the maths game: the child talked over MYNAH (barge-in)
                            await self.handle_actions(acts)
                    elif kind == "transcript":
                        self.heard_at = time.monotonic()
                        await self.send({"type": "heard", "text": m.get("text", "")})
                        acts = self.engine.on_transcript(m.get("text", ""), now, m.get("latency") or 0,
                                                         m.get("audio_duration_ms"))
                        await self.send({"type": "speech", "speaking": False})
                        await self.handle_actions(acts or [{"type": "progress"}])
                    elif kind == "error":
                        log.warning("stt error: %s", m.get("message"))
            except websockets.ConnectionClosed as exc:
                log.info("stt closed: %s", exc)
            if self.closed or self.engine.done:
                return
            # a stream that ends at once, again and again, without hearing anything is broken
            fails = 0 if heard or time.monotonic() - began > 10 else fails + 1
            if fails >= 3 and self.provider != "browser":
                voice.mark_down(self.provider, "stream keeps closing", seconds=120)
            if voice.is_down(self.provider) and not self.sim_token:
                if await self.switch_stt("provider unavailable"):
                    fails = 0
                    continue
            log.info("stt stream (%s) ended at %.1f s: reconnecting", self.provider, self.now())
            await asyncio.sleep(min(5.0, 0.2 * 2 ** fails))  # back off; never hammer the service
            try:
                await self.connect_stt()
            except Exception as exc:
                log.warning("stt reconnect failed: %s", exc)
                voice.mark_down(self.provider, f"reconnect failed: {exc}", seconds=120)
                if not self.sim_token and await self.switch_stt("reconnect failed"):
                    continue
                await self.send({"type": "error", "message": "Speech service disconnected."})
                return

    async def ticker(self):
        while not self.closed and not self.engine.done:
            await asyncio.sleep(0.1)
            if not self.cap_warned and self.now() > MAX_SESSION_S - CAP_WARN_S:
                self.cap_warned = True
                await self.before_cap()
                if self.engine.done:
                    return
            if self.now() > MAX_SESSION_S:  # a cap on streamed minutes, so nothing runs forever
                await self.send({"type": "summary", "summary": self.engine.summary(self.now())})
                await self.ws.close()
                return
            await self.handle_actions(self.engine.tick(self.now()))

    async def on_audio(self, data: bytes):
        self.clock.frame()
        if DEBUG_STT:
            import array
            a = array.array("h", data)
            self._lvl = max(getattr(self, "_lvl", 0), max((abs(x) for x in a), default=0))
            if self.clock.frames % 31 == 0:  # about once a second
                log.info("mic peak %d (of 32767), frames %d", self._lvl, self.clock.frames)
                self._lvl = 0
        if self.audio is not None:
            self.audio.extend(data)
        if self.stt is not None:
            try:
                await self.stt.send(data)
            except websockets.ConnectionClosed:
                pass


class Session(BaseSession):
    """A reading session (/ws/session)."""

    def __init__(self, ws: WebSocket, text_id: str, mode: str):
        self.text = library[text_id]
        super().__init__(ws, self.text.language, mode)
        self.cfg = TutorConfig.mynah()
        self.engine = TutorEngine(self.text, self.cfg, now=self.now())
        self.live_upto = -1
        self.prefetched: set[tuple] = set()

    @property
    def vad_silence_ms(self) -> int:
        return self.cfg.vad_silence_ms

    async def send_state(self):
        await self.send({"type": "state", **self.engine.snapshot(),
                         "speaking": self.engine.speaking, "tutor_busy": self.engine.tutor_busy})

    async def handle_actions(self, actions: list[dict]):
        if not actions:
            return
        for a in actions:
            if a["type"] == "say":
                sid = uuid.uuid4().hex[:8]
                try:
                    clips = [await clip_for(p, self.text) for p in a["parts"]]
                except Exception as exc:  # TTS failure must not kill the session
                    log.warning("tts failed: %s", exc)
                    self.engine.on_tutor_audio_end(self.now())
                    continue
                self.say_ids[sid] = self.now()
                await self.send({"type": "say", "id": sid, "kind": a["kind"], "clips": clips,
                                 "text": " ".join(c["text"] for c in clips)})
            elif a["type"] == "summary":
                await self.send({"type": "summary", "summary": a["summary"]})
            elif a["type"] == "pause":  # the child asked for a break
                await self.send({"type": "auto_pause"})
            elif a["type"] == "resume":  # "chalo!": the child is back
                await self.send({"type": "auto_resume"})
            elif a["type"] == "converse":  # the child said something that is not the text
                asyncio.create_task(self.converse(a["heard"], a["context"]))
        await self.send_state()
        if PREFETCH:
            asyncio.create_task(self.prefetch())

    async def converse(self, heard: str, ctx: dict):
        """Understand what the child meant, then let MYNAH answer and help."""
        await self.send({"type": "thinking"})
        res = await understand(heard, ctx)
        if DEBUG_STT:
            log.info("understood %r -> %s", heard, res)
        if res:
            await self.send({"type": "understood", "intent": res["intent"], "strategy": res["strategy"],
                             "source": res["source"], "heard": heard})
        await self.handle_actions(self.engine.respond(res, heard, self.now()) or [{"type": "progress"}])

    async def prefetch(self):
        """Synthesise what Buddy may say next (the current line, the words to practise),
        so a prompt or a practice word plays without waiting for synthesis."""
        e, t = self.engine, self.text
        if e.done:
            return
        line = t.line_range(min(e.line, len(t.line_words) - 1))
        parts = [("span", *line)] + [("span", j, j + 1) for j in e.drill]
        if e.mode == "read" and e.p < len(t.words):
            parts += [("span", e.p, e._phrase_end(e.p)), ("span", e.p, line[1])]
        for part in parts:
            if part in self.prefetched:
                continue
            self.prefetched.add(part)
            try:
                await clip_for(part, t)
            except Exception as exc:
                log.warning("prefetch failed: %s", exc)

    async def warm_up(self):
        lang = self.text.language
        await asyncio.gather(*(speech.get(s, lang, 1.0) for s in PHRASES[lang].values()),
                             *(speech.get(t, lg, pace, pitch, temp) for t, lg, pace, pitch, temp in coach.all_lines()
                               if lg == lang),
                             clip_for(("title",), self.text), return_exceptions=True)
        await self.prefetch()

    async def on_partial(self, text: str, now: float):
        """A partial transcript mid-utterance: show how far the child has got, without judging
        anything yet (corrections wait for the final transcript)."""
        upto = self.engine.on_partial(text, now)
        if upto is not None and upto > self.live_upto:  # partials can wobble: only move forward
            self.live_upto = upto
            await self.send({"type": "live", "from": self.engine.p, "upto": upto, "text": text})

    def on_control(self, msg: dict):
        kind = msg.get("type")
        if kind == "stt":  # browser speech recognition (no-key mode) posts its text here
            if isinstance(self.stt, voice.BrowserStream):
                self.stt.push(msg)
            return
        if kind == "live":  # microphone permission granted and audio flowing
            self.engine.restart_clock(self.now())
        elif kind == "pause":
            self.engine.pause(self.now())
        elif kind == "resume":
            self.engine.resume(self.now())
        elif kind == "audio_start":
            self.engine.on_tutor_audio_start(self.now())
        elif kind == "audio_done":
            self.say_ids.pop(msg.get("id"), None)
            self.engine.on_tutor_audio_end(self.now())

    def save(self):
        if self.sim_token:  # simulated sessions: no credits used; keep the record for the test agent
            sim.store_record(self.sim_token, {
                "id": self.id, "text_id": self.text.id, "mode": self.mode,
                "summary": self.engine.summary(self.now()), "log": self.engine.log,
                "stt_events": self.stt_events, "utterances": getattr(self.stt, "utterances", []),
                "tts_offline": tts.offline_count})
            return
        usage.add(stt_stream_seconds=self.clock.seconds)
        if not SAVE_SESSIONS:
            return
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        record = {"id": self.id, "text_id": self.text.id, "mode": self.mode,
                  "summary": self.engine.summary(self.now()), "log": self.engine.log,
                  "stt_events": self.stt_events}
        (SESSIONS_DIR / f"{self.id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1))
        if self.audio:
            (SESSIONS_DIR / f"{self.id}.pcm").write_bytes(bytes(self.audio))


class MathSession(BaseSession):
    """A maths game session (/ws/maths): Bhookha Saanp, played hands-free by voice."""

    def __init__(self, ws: WebSocket, level: int, language: str, mode: str):
        super().__init__(ws, language, mode)
        if mode == "demo" and not self.sim_token:
            self.provider = "browser"  # the demo child's words arrive as text: no listener, no credits
        self.engine = MathEngine(level, language, seed=int(time.time() * 1000) % (1 << 30), now=self.now())
        self.demo = DemoChild(language) if mode == "demo" else None
        self.demo_task: asyncio.Task | None = None

    @property
    def vad_silence_ms(self) -> int:
        return self.engine.cfg.vad_silence_ms

    async def send_state(self):
        await self.send({"type": "state", **self.engine.snapshot()})

    async def handle_actions(self, actions: list[dict]):
        """Send the snake's moves at once (they start while MYNAH's next line is being prepared),
        then MYNAH's lines; open the mic when she is done."""
        if not actions:
            return
        for a in actions:
            t = a["type"]
            if t == "say":
                sid = uuid.uuid4().hex[:8]
                try:
                    clips = [c for p in a["parts"] for c in await math_clips(p, self.engine)]
                except Exception as exc:  # TTS failure must not kill the session
                    log.warning("tts failed: %s", exc)
                    await self.handle_actions(self.engine.on_tutor_audio_end(self.now()))
                    continue
                self.say_ids[sid] = self.now()
                extra = {k: a[k] for k in ("path_id", "slow") if k in a}
                await self.send({"type": "say", "id": sid, "kind": a["kind"], "clips": clips,
                                 "text": self.engine.text_of(a["parts"]), **extra})
                if LOG_LATENCY and getattr(self, "heard_at", None):
                    log.info("latency: heard -> say %.0f ms", 1000 * (time.monotonic() - self.heard_at))
            elif t == "converse":
                asyncio.create_task(self.converse(a["heard"], a["context"]))
            elif t == "listen":
                await self.send(a)
                if self.demo and not a.get("wake"):
                    self.schedule_demo()
            elif t == "progress":
                continue
            else:  # board, offer, heard_number, move, yawn, show_path, goal, pause, resume, summary ...
                if t == "move" and LOG_LATENCY and getattr(self, "heard_at", None):
                    log.info("latency: heard -> move %.0f ms", 1000 * (time.monotonic() - self.heard_at))
                await self.send(a)
        await self.send_state()

    async def converse(self, heard: str, ctx: dict):
        await self.send({"type": "thinking"})
        res = await understand(heard, ctx, mode="maths")
        if res:
            await self.send({"type": "understood", "intent": res["intent"], "strategy": res["strategy"],
                             "source": res["source"], "heard": heard})
        await self.handle_actions(self.engine.respond(res, heard, self.now()) or [])

    async def before_cap(self):
        await self.handle_actions(self.engine.goodbye(self.now()))

    async def warm_up(self):
        """Record (or find) the lines MYNAH says most, so the first question plays at once."""
        e = self.engine
        lang = e.lang
        parts = [("m", sit, i, {}) for sit in ("think", "did_you_say", "did_not_hear", "confirm_no", "one_more")
                 for i in range(len(math_coach.LINES[lang][sit]))]
        await asyncio.gather(*(math_clips(p, e) for p in parts), return_exceptions=True)

    # ---- the demo child (no microphone, no keys) ----------------------------------------------
    def schedule_demo(self):
        if self.demo_task and not self.demo_task.done():
            self.demo_task.cancel()
        self.demo_task = asyncio.create_task(self._demo_turn())

    async def _demo_turn(self):
        await asyncio.sleep(1.2)  # a child takes a moment
        e = self.engine
        if self.closed or e.tutor_busy:
            return
        text = self.demo.line(e)
        if not text:
            return
        self.demo_wait = asyncio.get_running_loop().create_future()
        await self.send({"type": "demo_child", "text": text, "lang": e.lang})
        try:  # the page says it aloud, then tells us it has finished
            await asyncio.wait_for(self.demo_wait, 8.0)
        except asyncio.TimeoutError:
            pass
        now = self.now()
        await self.handle_actions(e.on_speech_start(now))
        await self.send({"type": "heard", "text": text})
        self.heard_at = time.monotonic()
        await self.handle_actions(e.on_transcript(text, self.now(), 0, None) or [])

    def on_control(self, msg: dict) -> list[dict] | None:
        kind = msg.get("type")
        now = self.now()
        e = self.engine
        if kind == "stt":
            if isinstance(self.stt, voice.BrowserStream):
                self.stt.push(msg)
            return None
        if kind == "live":
            e.restart_clock(now)
        elif kind == "pause":
            return e.pause(now) or [{"type": "pause"}]
        elif kind == "resume":
            return e.resume(now)
        elif kind == "audio_start":
            e.on_tutor_audio_start(now)
        elif kind == "audio_done":
            self.say_ids.pop(msg.get("id"), None)
            if not self.say_ids or msg.get("last"):
                return e.on_tutor_audio_end(now)
        elif kind == "barge_in":  # the page heard the child over MYNAH and stopped her
            self.say_ids.clear()
            return e.on_speech_start(now)
        elif kind == "vad_end":
            e.on_speech_end(now)
        elif kind == "tap":
            return e.on_tap(str(msg.get("path_id", "")), now)
        elif kind == "demo_done":
            w = getattr(self, "demo_wait", None)
            if w and not w.done():
                w.set_result(True)
        return None

    def save(self):
        if self.sim_token:
            sim.store_record(self.sim_token, {"id": self.id, "mode": "maths", "summary": self.engine.summary(self.now()),
                                              "log": self.engine.log, "stt_events": self.stt_events})
            return
        usage.add(stt_stream_seconds=self.clock.seconds)
        if not SAVE_SESSIONS:
            return
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        record = {"id": self.id, "kind": "maths", "level": self.engine.level, "language": self.language,
                  "summary": self.engine.summary(self.now()), "log": self.engine.log, "stt_events": self.stt_events}
        (SESSIONS_DIR / f"{self.id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1))
        if self.audio:
            (SESSIONS_DIR / f"{self.id}.pcm").write_bytes(bytes(self.audio))


def _admit(ws: WebSocket, ip: str) -> bool:
    return (len(live_sessions) < MAX_SESSIONS
            and sum(1 for x in live_sessions.values() if x.ip == ip) < MAX_SESSIONS_PER_IP
            and limiter.check("session", ip))


@app.websocket("/ws/maths")
async def maths_ws(ws: WebSocket):
    """First message: {"type": "start", "level": 3, "language": "hi-IN", "mode": "mic" | "demo"}."""
    await ws.accept()
    ip = client_ip(ws)
    if not _admit(ws, ip):
        await ws.send_text(json.dumps({"type": "error", "message": "MYNAH is busy right now. Please try again in a minute."}))
        await ws.close()
        return
    try:
        start = json.loads(await ws.receive_text())
    except (WebSocketDisconnect, ValueError):
        return
    lang = start.get("language")
    try:
        level = int(start.get("level", 1))
    except (TypeError, ValueError):
        level = 0
    if start.get("type") != "start" or lang not in LANGUAGES or level not in MATH_LEVELS:
        await ws.send_text(json.dumps({"type": "error", "message": "Unknown level or language."}))
        await ws.close()
        return
    s = MathSession(ws, level, lang, "demo" if start.get("mode") == "demo" else "mic")
    s.ip = ip
    live_sessions[s.id] = s
    warm = asyncio.create_task(s.warm_up())
    try:
        try:
            await s.connect_stt()
        except Exception as exc:
            if s.sim_token:
                raise
            voice.mark_down(s.provider, f"connect failed: {exc}", seconds=120)
            s.provider = voice.stt_provider()
            await s.connect_stt()
    except Exception:
        warm.cancel()
        log.exception("could not start maths session")
        live_sessions.pop(s.id, None)
        await s.send({"type": "error", "message": "Could not reach the speech service. Please try again."})
        await ws.close()
        return
    tasks = [warm, asyncio.create_task(s.stt_reader()), asyncio.create_task(s.ticker())]
    await s.send({"type": "ready", "session": s.id, "stt": s.provider, "tts": voice.tts_provider(),
                  "level": level, "mode": s.mode})
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                await s.on_audio(msg["bytes"])
            elif msg.get("text"):
                data = json.loads(msg["text"])
                if data.get("type") == "stop":
                    if not s.engine.done:
                        await s.handle_actions(s.engine._goodbye(s.now()))
                    break
                acts = s.on_control(data)
                if data.get("type") == "live" and s.engine.turn == "idle" and not s.engine.done:
                    await s.handle_actions(s.engine.start(s.now()))  # hello and the first question
                elif acts:
                    await s.handle_actions(acts)
                elif data.get("type") in ("pause", "resume"):
                    await s.send_state()
    except WebSocketDisconnect:
        pass
    finally:
        live_sessions.pop(s.id, None)
        s.closed = True
        for t in tasks + ([s.demo_task] if s.demo_task else []):
            t.cancel()
        if s.stt is not None:
            await s.stt.close()
        s.save()
        try:
            await ws.close()
        except Exception:
            pass


@app.websocket("/ws/session")
async def session_ws(ws: WebSocket):
    await ws.accept()
    ip = client_ip(ws)
    if (len(live_sessions) >= MAX_SESSIONS
            or sum(1 for x in live_sessions.values() if x.ip == ip) >= MAX_SESSIONS_PER_IP
            or not limiter.check("session", ip)):
        await ws.send_text(json.dumps({"type": "error", "message": "MYNAH is busy right now. Please try again in a minute."}))
        await ws.close()
        return
    try:
        start = json.loads(await ws.receive_text())
    except (WebSocketDisconnect, ValueError):
        return
    text_id = start.get("text_id")
    if start.get("type") != "start" or text_id not in library:
        await ws.send_text(json.dumps({"type": "error", "message": "Unknown text."}))
        await ws.close()
        return
    s = Session(ws, text_id, start.get("mode", "mic"))
    s.ip = ip
    live_sessions[s.id] = s
    warm = asyncio.create_task(s.warm_up())
    try:
        try:
            await s.connect_stt()
        except Exception as exc:
            if s.sim_token:
                raise
            voice.mark_down(s.provider, f"connect failed: {exc}", seconds=120)
            s.provider = voice.stt_provider()
            await s.connect_stt()
    except Exception as exc:
        warm.cancel()
        log.exception("could not start session")
        live_sessions.pop(s.id, None)
        await s.send({"type": "error", "message": "Could not reach the speech service. Please try again."})
        await ws.close()
        return
    s.engine.restart_clock(s.now())  # the reader starts once the microphone is live
    tasks = [warm, asyncio.create_task(s.stt_reader()), asyncio.create_task(s.ticker())]
    await s.send({"type": "ready", "session": s.id, "stt": s.provider, "tts": voice.tts_provider()})
    await s.send_state()
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                await s.on_audio(msg["bytes"])
            elif msg.get("text"):
                data = json.loads(msg["text"])
                if data.get("type") == "stop":
                    if not s.engine.done:
                        await s.send({"type": "summary", "summary": s.engine.summary(s.now())})
                    break
                s.on_control(data)
                if data.get("type") == "live":  # microphone is on: greet and demonstrate the opening line
                    await s.handle_actions(s.engine.start(s.now()))
                elif data.get("type") in ("audio_done", "pause", "resume"):
                    await s.send_state()
    except WebSocketDisconnect:
        pass
    finally:
        live_sessions.pop(s.id, None)
        s.closed = True
        for t in tasks:
            t.cancel()
        if s.stt is not None:
            await s.stt.close()
        s.save()
        try:
            await ws.close()
        except Exception:
            pass


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
