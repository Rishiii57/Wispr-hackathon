"""Swappable voice providers for MYNAH: who listens (speech-to-text) and who speaks (text-to-speech).

Speech-to-text, picked by STT_PROVIDER or automatically from the keys in .env:
  sarvam   Sarvam Saaras v4 realtime streaming (word-by-word partials + final per utterance)
  gnani    Gnani Prisma v2.5 streaming (final per utterance)
  browser  no key: the browser's own speech recognition (Web Speech API) sends text over the
           session socket instead of audio. This is what a fresh clone runs on.

Text-to-speech, picked by TTS_PROVIDER or automatically:
  sarvam   Sarvam Bulbul v4 persona voices (a warm teacher voice per language)
  gnani    Gnani Timbre v3.0 (voice Lakshmi)
  cache    no key: only clips already in cache/tts (shipped with the repo) are used; anything
           else is spoken by the browser's own speech synthesis.

Every stream adapter yields the same normalised events, so the session code does not care
which provider is behind it:
  {"type": "speech_start"}
  {"type": "partial", "text": "..."}              (Sarvam and browser only)
  {"type": "transcript", "text": "...", "latency": ms, "audio_duration_ms": ms}
  {"type": "error", "message": "..."}
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import time
from urllib.parse import urlencode

import httpx
import websockets

from . import gnani
from .gnani import TTS_DIR, usage

log = logging.getLogger("tutor.voice")

SARVAM_API = "https://api.sarvam.ai"
SARVAM_STT_WS = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
SARVAM_STT_MODEL = os.environ.get("SARVAM_STT_MODEL", "saaras:v4")
SARVAM_TTS_MODEL = os.environ.get("SARVAM_TTS_MODEL", "bulbul:v4-flash")
# MYNAH's voice in each language: Bulbul v4 personas made for children's and teaching content
SARVAM_VOICES = {
    "en-IN": os.environ.get("SARVAM_VOICE_EN", "nupur_en_kids"),
    "hi-IN": os.environ.get("SARVAM_VOICE_HI", "ritu_hi_kids"),
    "gu-IN": os.environ.get("SARVAM_VOICE_GU", "pooja_gu_conversational"),
}
# the synthetic demo child: a different voice, pitched up (never a real child's voice)
SARVAM_CHILD_VOICES = {"en-IN": "aditi_en_stories", "hi-IN": "chhavi_hi_kids", "gu-IN": "pooja_gu_customer"}
SARVAM_CHILD_PITCH = 0.25


def _key(name: str) -> str:
    return os.environ.get(name, "").strip()


# ---- provider health: a provider out of credit (or failing again and again) is skipped for a while,
# so MYNAH switches to the next one mid-session instead of retrying into a wall
DOWN_S = float(os.environ.get("PROVIDER_DOWN_S", "600"))
_down: dict[str, tuple[float, str]] = {}
_QUOTA_WORDS = ("quota", "credit", "insufficient", "exhausted", "unauthor", "invalid api key", "invalid_api_key",
                "forbidden", "payment required")


def mark_down(provider: str, reason: str = "", seconds: float = DOWN_S) -> None:
    if provider in ("sarvam", "gnani"):
        if not is_down(provider):
            log.warning("%s unavailable for %.0f s: %s", provider, seconds, reason[:160])
        _down[provider] = (time.monotonic() + seconds, reason[:160])


def is_down(provider: str) -> bool:
    d = _down.get(provider)
    return bool(d) and d[0] > time.monotonic()


def looks_like_quota(text: str) -> bool:
    """An error that retrying won't fix: out of credit, a wrong or expired key."""
    t = (text or "").lower()
    if "rate_limit" in t or "rate limit" in t or "too many requests" in t:
        return False  # busy for a moment: back off and retry, don't give up on the provider
    return any(w in t for w in _QUOTA_WORDS)


def has_sarvam() -> bool:
    return bool(_key("SARVAM_API_KEY")) and not is_down("sarvam")


def has_gnani() -> bool:
    return bool(_key("GNANI_API_KEY")) and not is_down("gnani")


def stt_provider() -> str:
    want = os.environ.get("STT_PROVIDER", "auto").lower()
    if want == "sarvam" and has_sarvam() or want == "gnani" and has_gnani() or want == "browser":
        return want  # (a forced provider that is out of credit falls through to the next one)
    if want not in ("auto", "sarvam", "gnani"):
        log.warning("unknown STT_PROVIDER=%s, choosing automatically", want)
    return "sarvam" if has_sarvam() else "gnani" if has_gnani() else "browser"


def tts_provider() -> str:
    want = os.environ.get("TTS_PROVIDER", "auto").lower()
    if want == "sarvam" and has_sarvam() or want == "gnani" and has_gnani() or want == "cache":
        return want
    return "sarvam" if has_sarvam() else "gnani" if has_gnani() else "cache"


# =====================================================================================
# Speech-to-text streams
# =====================================================================================
class GnaniStream:
    """Prisma v2.5 already speaks our event language; just parse it."""

    name = "gnani"

    def __init__(self, ws):
        self.ws = ws

    @classmethod
    async def open(cls, lang: str, vad_silence_ms: int):
        return cls(await gnani.open_stt(lang, vad_silence_ms))

    def __aiter__(self):
        return self

    async def __anext__(self) -> dict:
        try:
            raw = await self.ws.recv()
        except websockets.ConnectionClosed:
            raise StopAsyncIteration
        m = json.loads(raw)
        if m.get("type") == "error" and looks_like_quota(str(m.get("message"))):
            return {"type": "provider_down", "message": str(m.get("message"))}
        return m

    async def send(self, data: bytes):
        await self.ws.send(data)

    async def close(self):
        await self.ws.close()


class SarvamStream:
    """Sarvam Saaras v4 realtime: base64 JSON audio in, VAD + partial + final transcripts out.

    `mode=verbatim` keeps what the child actually said (disfluencies and misreadings included):
    a reading tutor must never have the speech model 'fix' a child's mistake. No keyterms or
    prompt are sent for the same reason: biasing toward the text would hide wrong words."""

    name = "sarvam"
    FRAME = 3200  # 100 ms of 16 kHz PCM16 per message

    def __init__(self, ws, vad_silence_ms: int):
        self.ws = ws
        self.buf = bytearray()
        self.vad_silence_ms = vad_silence_ms
        self.speech_started = None
        self.speech_ended = None
        self.audio_s = 0.0

    @classmethod
    async def open(cls, lang: str, vad_silence_ms: int):
        q = {"language_code": lang, "model": SARVAM_STT_MODEL, "stream_type": "fast", "mode": "verbatim",
             "sample_rate": "16000", "encoding": "linear16",
             "silence_duration_ms": str(int(os.environ.get("SARVAM_SILENCE_MS", max(vad_silence_ms, 400)))),
             "threshold": os.environ.get("SARVAM_VAD_THRESHOLD", "0.3")}
        ws = await websockets.connect(f"{SARVAM_STT_WS}?{urlencode(q)}",
                                      additional_headers={"Api-Subscription-Key": _key("SARVAM_API_KEY")},
                                      max_size=2 ** 22, ping_interval=20)
        usage.add(stt_sessions=1)
        return cls(ws, int(q["silence_duration_ms"]))

    def __aiter__(self):
        return self

    async def __anext__(self) -> dict:
        while True:
            try:
                raw = await self.ws.recv()
            except websockets.ConnectionClosed as exc:
                log.info("sarvam stt closed: %s", exc)
                raise StopAsyncIteration
            m = json.loads(raw)
            ev = m.get("event")
            now = time.monotonic()
            if ev == "vad.speech_start":
                self.speech_started, self.speech_ended = now, None
                return {"type": "speech_start"}
            if ev == "vad.speech_end":
                self.speech_ended = now
                continue
            if ev == "transcript.partial":
                if m.get("text", "").strip():
                    return {"type": "partial", "text": m["text"]}
                continue
            if ev == "transcript.final":
                end = self.speech_ended or now
                dur = (end - self.speech_started) * 1000 if self.speech_started else None
                self.speech_started = None
                # the engine subtracts its own vad silence from (now - latency); report ours instead
                latency = (now - end) * 1000 + max(0, self.vad_silence_ms - 300)
                return {"type": "transcript", "text": m.get("text", ""), "latency": latency,
                        "audio_duration_ms": dur}
            if ev == "error":
                log.warning("sarvam stt error: %s %s", m.get("code"), m.get("message"))
                if looks_like_quota(f"{m.get('code')} {m.get('message')}"):
                    return {"type": "provider_down", "message": str(m.get("message"))}
                if m.get("is_fatal"):
                    raise StopAsyncIteration
                return {"type": "error", "message": m.get("message")}
            if ev == "session.end":
                log.info("sarvam session end: %s", {k: v for k, v in m.items() if k != "event"})
                try:
                    usage.add(stt_stream_seconds=float(m.get("audio_duration_s") or 0))
                except ValueError:
                    pass

    async def send(self, data: bytes):
        self.buf.extend(data)
        while len(self.buf) >= self.FRAME:
            chunk, self.buf = bytes(self.buf[:self.FRAME]), self.buf[self.FRAME:]
            await self.ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(chunk).decode()}))

    async def close(self):
        try:
            await self.ws.send(json.dumps({"event": "end"}))
        except Exception:
            pass
        await self.ws.close()


class BrowserStream:
    """No key: the browser runs speech recognition and posts text events on the session socket.

    The page sends {"type": "stt", "event": "speech_start" | "partial" | "final", "text": ...};
    the session pushes them here and the reader loop consumes them like any other provider."""

    name = "browser"

    def __init__(self):
        self.q: asyncio.Queue = asyncio.Queue()
        self.closed = False
        self.started_at = None

    def push(self, msg: dict):
        ev, text = msg.get("event"), str(msg.get("text", ""))[:500]
        now = time.monotonic()
        if ev == "speech_start":
            self.started_at = now
            self.q.put_nowait({"type": "speech_start"})
        elif ev == "partial" and text.strip():
            if self.started_at is None:
                self.started_at = now
                self.q.put_nowait({"type": "speech_start"})
            self.q.put_nowait({"type": "partial", "text": text})
        elif ev == "final":
            dur = (now - self.started_at) * 1000 if self.started_at else None
            self.started_at = None
            # browsers report a final ~0.5-1 s after speech ends; count it from 'now' minus 300 ms vad
            self.q.put_nowait({"type": "transcript", "text": text, "latency": 0, "audio_duration_ms": dur})

    def __aiter__(self):
        return self

    async def __anext__(self) -> dict:
        if self.closed:
            raise StopAsyncIteration
        m = await self.q.get()
        if m is None:
            raise StopAsyncIteration
        return m

    async def send(self, data: bytes):
        pass  # audio is never sent to the server in this mode

    async def close(self):
        self.closed = True
        self.q.put_nowait(None)


async def open_stream(provider: str, lang: str, vad_silence_ms: int):
    if provider == "sarvam":
        return await SarvamStream.open(lang, vad_silence_ms)
    if provider == "gnani":
        return await GnaniStream.open(lang, vad_silence_ms)
    return BrowserStream()


# =====================================================================================
# Text-to-speech
# =====================================================================================
class Speech:
    """MYNAH's voice. Returns the cached clip's file name, synthesising it on first use, or
    None when the clip has to be spoken by the browser (no key and not in the shipped cache).

    The cache is shared by all providers and keyed by provider, voice and text, so a clone
    with no keys still plays every clip the team synthesised before."""

    def __init__(self):
        self.gnani = gnani.TTS()
        self.offline = self.gnani.offline  # RB_TTS_OFFLINE (automated tests only)
        self._client = httpx.AsyncClient(timeout=30)
        self._inflight: dict[str, asyncio.Future] = {}
        self._slots = asyncio.Semaphore(int(os.environ.get("TTS_CONCURRENCY", "3")))

    @property
    def provider(self) -> str:
        return tts_provider()

    @staticmethod
    def sarvam_key(text: str, lang: str, pace: float, speaker: str, pitch: float = 0.0,
                   codec: str = "mp3", sample_rate: int = 24000, temperature: float | None = None) -> str:
        raw = f"sarvam|{SARVAM_TTS_MODEL}|{speaker}|{lang}|{pace}|{pitch}|{codec}|{sample_rate}|{text.strip()}"
        if temperature is not None:  # only the coach's toned lines carry it (older keys stay valid)
            raw += f"|t{temperature}"
        return hashlib.sha1(raw.encode()).hexdigest()[:20]

    async def get(self, text: str, lang: str, speed: float = 1.0, pitch: float = 0.0,
                  temperature: float | None = None) -> str | None:
        """A teacher clip (mp3). File name in cache/tts, or None for browser speech.

        pitch and temperature (expressiveness) give the coach's tones on Sarvam; Gnani ignores them."""
        prov = self.provider
        if self.offline:
            return f"{await self.gnani.get(text, lang, speed)}.mp3"
        sk = self.sarvam_key(text, lang, speed, SARVAM_VOICES.get(lang, "ritu_hi_kids"), pitch,
                             temperature=temperature)
        gk = gnani.TTS.key(text, lang, speed)
        mine, other = {"sarvam": (sk, gk), "gnani": (gk, sk), "cache": (sk, gk)}[prov]
        if (TTS_DIR / f"{mine}.mp3").exists():
            return f"{mine}.mp3"
        if (TTS_DIR / f"{other}.mp3").exists() and os.environ.get("TTS_PROVIDER", "auto").lower() != prov:
            return f"{other}.mp3"  # already recorded (e.g. the shipped Sarvam clips): no new credits, same voice
        try:
            if prov == "sarvam":
                await self._sarvam(sk, text, lang, speed, SARVAM_VOICES.get(lang, "ritu_hi_kids"), pitch,
                                   temperature=temperature)
                return f"{sk}.mp3"
            if prov == "gnani":
                return f"{await self.gnani.get(text, lang, speed)}.mp3"
        except Exception as exc:  # provider down or out of credit: fall back to any cached voice
            log.warning("tts %s failed: %s", prov, exc)
            if looks_like_quota(str(exc)) or " 401" in str(exc) or " 403" in str(exc):
                mark_down(prov, str(exc))
            if not (TTS_DIR / f"{other}.mp3").exists():
                if prov == "sarvam" and has_gnani():
                    return f"{await self.gnani.get(text, lang, speed)}.mp3"
                return None
        if (TTS_DIR / f"{other}.mp3").exists():
            return f"{other}.mp3"
        return None

    async def child_wav(self, text: str, lang: str, speed: float = 0.9) -> str | None:
        """The synthetic demo child reading (16 kHz WAV). File name in cache/tts, or None."""
        if self.offline or self.provider == "gnani" or not has_sarvam():
            gk = gnani.TTS.key(text, lang, speed, voice="Riyaa", container="wav", sample_rate=16000)
            if (TTS_DIR / f"{gk}.wav").exists():
                return f"{gk}.wav"
            if self.offline or has_gnani():
                k = await self.gnani.get(text, lang, speed, voice="Riyaa", container="wav", sample_rate=16000)
                return f"{k}.wav"
        spk = SARVAM_CHILD_VOICES.get(lang, "chhavi_hi_kids")
        sk = self.sarvam_key(text, lang, speed, spk, SARVAM_CHILD_PITCH, "wav", 16000)
        if (TTS_DIR / f"{sk}.wav").exists():
            return f"{sk}.wav"
        if has_sarvam():
            await self._sarvam(sk, text, lang, speed, spk, SARVAM_CHILD_PITCH, "wav", 16000)
            return f"{sk}.wav"
        return None

    async def _sarvam(self, k: str, text: str, lang: str, pace: float, speaker: str, pitch: float = 0.0,
                      codec: str = "mp3", sample_rate: int = 24000, temperature: float | None = None):
        if k in self._inflight:
            await self._inflight[k]
            return
        fut = asyncio.get_running_loop().create_future()
        self._inflight[k] = fut
        try:
            body = {"text": text, "language_code": lang, "speaker": speaker, "model": SARVAM_TTS_MODEL,
                    "pace": pace, "output_audio_codec": codec, "speech_sample_rate": sample_rate}
            if pitch:
                body["pitch"] = pitch
            if temperature is not None:
                body["temperature"] = temperature
            for attempt in range(6):
                async with self._slots:
                    r = await self._client.post(f"{SARVAM_API}/text-to-speech", json=body,
                                                headers={"api-subscription-key": _key("SARVAM_API_KEY")})
                if r.status_code == 429 and attempt < 5:
                    await asyncio.sleep(min(8.0, 0.6 * 2 ** attempt))
                    continue
                if r.status_code >= 400:
                    raise RuntimeError(f"sarvam tts {r.status_code}: {r.text[:200]}")
                break
            audio = b"".join(base64.b64decode(a) for a in r.json()["audios"])
            path = TTS_DIR / f"{k}.{codec}"
            tmp = path.with_suffix(".part")
            tmp.write_bytes(audio)
            tmp.rename(path)
            usage.add(tts_calls=1, tts_chars=len(text))
            fut.set_result(k)
        except Exception as exc:
            fut.set_exception(exc)
            fut.exception()
            raise
        finally:
            self._inflight.pop(k, None)


def describe() -> dict:
    """What the app is running on, for the page and the health check (never the keys)."""
    return {"stt": stt_provider(), "tts": tts_provider(),
            "keys": {"sarvam": bool(_key("SARVAM_API_KEY")), "gnani": bool(_key("GNANI_API_KEY"))},
            "unavailable": {p: r for p, (t, r) in _down.items() if t > time.monotonic()}}
