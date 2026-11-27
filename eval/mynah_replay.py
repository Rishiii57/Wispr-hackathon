"""Score MYNAH's teaching rules (TutorConfig.mynah()) on the recorded synthetic readings. No API calls.

    python -m eval.mynah_replay

Each recording in eval/runs is replayed through the tutor engine with MYNAH's settings. A scripted
reader cannot answer MYNAH, so each reading is judged on MYNAH's first intervention only:

  caught      the first correction was at (or next to) a word the reader really got wrong
  false alarm the first correction was somewhere the reader was right
  quiet       MYNAH never corrected anything

Clean readings should be quiet; readings with a wrong or skipped word should be caught.
"""
import json
from collections import Counter

from backend.content import load_library
from backend.tutor import TutorConfig

from .replay import RUNS, replay

INTERVENTIONS = ("rewind", "model_line", "correction", "word_by_word", "read_past")


def score() -> dict:
    lib = load_library()
    out: dict[str, Counter] = {}
    praise = Counter()
    for f in sorted(RUNS.glob("*.json")):
        run = json.loads(f.read_text())
        meta = run["meta"]
        if meta["variant"] == "demo":
            continue
        eng, _ = replay(run, lib[meta["text_id"]], TutorConfig.mynah())
        group = "clean" if meta["variant"].startswith("clean") else meta["variant"]
        c = out.setdefault(group, Counter())
        c["readings"] += 1
        c["flagged for the teacher"] += len(eng.review)
        for e in eng.log:
            if e["event"] == "coach":
                praise.update(e["said"])
        errors = {t["word"] for t in meta["truth"] if t["type"] in ("sub", "skip")}
        first = next((e for e in eng.log if e["event"] in INTERVENTIONS), None)
        if first is None:
            c["quiet"] += 1
            continue
        words = [] if first["event"] == "word_by_word" else (first.get("words") or [first.get("word")])
        real = any(w is not None and abs(w - e) <= 1 for w in words for e in errors)
        c["caught" if real else "false alarm"] += 1
    return {"groups": {g: dict(c) for g, c in sorted(out.items())}, "coach": dict(praise.most_common())}


if __name__ == "__main__":
    res = score()
    for g, c in res["groups"].items():
        print(f"{g:6s}", c)
    print("coach lines said:", res["coach"])
