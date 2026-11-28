"""Pre-generate MYNAH's audio with the current TTS provider, so a clone with no keys still hears
MYNAH's real voice: every phrase in every language, every title and line, every single word
(said slowly, for word practice), and the demo child's readings.

    python -m backend.pregen            # phrases, titles, lines, words, demo child
    python -m backend.pregen --no-words # skip the single words
    python -m backend.pregen --maths    # only the maths game: every line piece, fruit, operation, numbers 0-200
"""
import argparse
import asyncio
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from .content import load_library  # noqa: E402
from .gnani import usage  # noqa: E402
from .main import DEMO_DIR, DEMO_SPEED, SPAN_SPEED, WORD_SPEED, _demo_plan, span_text, speech  # noqa: E402
from .coach import all_lines  # noqa: E402
from .phrases import PHRASES  # noqa: E402


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-words", action="store_true")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--coach-only", action="store_true", help="only the coach's varied lines (backend/coach.py)")
    ap.add_argument("--maths", action="store_true", help="only the maths game's clips (backend/math_coach.py)")
    ap.add_argument("--dry-run", action="store_true", help="count the clips still to record; call no service")
    args = ap.parse_args()
    print(f"provider: {speech.provider}")
    if args.maths:
        await _maths(args)
        return
    jobs = [(text, lang, pace, pitch, temp) for text, lang, pace, pitch, temp in all_lines()]
    for lang, phrases in ({} if args.coach_only else PHRASES).items():
        jobs += [(p, lang, 1.0) for p in phrases.values()]
    for t in ([] if args.coach_only else load_library().values()):
        jobs.append((t.title, t.language, SPAN_SPEED))
        for a, b in t.line_words:
            jobs.append((span_text(t, a, b), t.language, SPAN_SPEED))
            if not args.no_words:
                jobs += [(span_text(t, p, p + 1), t.language, WORD_SPEED) for p in range(a, b)]
    jobs = list(dict.fromkeys(jobs))
    before = usage.data["tts_calls"]
    sem = asyncio.Semaphore(args.parallel)
    failed = 0

    async def run(coro):
        nonlocal failed
        async with sem:
            try:
                await coro
            except Exception as exc:
                failed += 1
                print("failed:", exc)

    await asyncio.gather(*(run(speech.get(*j)) for j in jobs))
    print(f"{len(jobs)} teacher clips ready")
    if args.coach_only:
        print(f"{usage.data['tts_calls'] - before} new TTS calls, {failed} failed")
        return
    await asyncio.gather(*(run(speech.child_wav(text, lang, DEMO_SPEED)) for text, lang in _child_jobs()))
    print(f"demo child clips ready; {usage.data['tts_calls'] - before} new TTS calls, {failed} failed")


async def _maths(args):
    """MYNAH's maths voice: with these clips a clone with no keys joins every maths line from
    recorded pieces (backend/main.py math_clips). Needs a speech key (Sarvam recommended)."""
    from . import math_coach
    from .main import _cached
    jobs = math_coach.all_pieces()
    todo = [j for j in jobs if not await _cached(*j)]
    chars = sum(len(j[0]) for j in todo)
    print(f"{len(jobs)} maths clips, {len(todo)} still to record ({chars} characters)")
    if args.dry_run or not todo:
        return
    if speech.provider == "cache":
        print("no speech key: nothing recorded (set SARVAM_API_KEY)")
        return
    before = usage.data["tts_calls"]
    sem = asyncio.Semaphore(args.parallel)
    failed = 0

    async def run(j):
        nonlocal failed
        async with sem:
            try:
                await speech.get(*j)
            except Exception as exc:
                failed += 1
                print("failed:", exc)

    await asyncio.gather(*(run(j) for j in todo))
    print(f"{usage.data['tts_calls'] - before} new TTS calls, {failed} failed")


def _child_jobs():
    out = []
    for t in load_library().values():
        if not (DEMO_DIR / t.id / "demo.json").exists():
            continue
        plan = _demo_plan(t.id)
        words = [w.display for w in t.words]
        texts = [" ".join(words[a:b]) for a, b in t.line_words]
        if plan["mistake"]:
            m = plan["mistake"]
            a, b = t.line_words[m["line"]]
            texts += [" ".join(m["said"] if i == m["word"] else words[i] for i in range(a, b)), words[m["word"]]]
        if plan["stall"]:
            s = plan["stall"]
            a, b = t.line_words[s["line"]]
            texts += [" ".join(words[a:s["word"]]), " ".join(words[s["word"]:b])]
        out += [(x, t.language) for x in texts if x]
    from .main import DEMO_CHILD_LINES
    out += [(v, lang) for d in DEMO_CHILD_LINES.values() for lang, v in d.items()]
    return list(dict.fromkeys(out))


if __name__ == "__main__":
    asyncio.run(main())
