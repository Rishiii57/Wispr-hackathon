"""The maths Demo player and the /ws/maths socket: a whole hands-free session with no mic and no keys."""
import json
import os

import pytest

from backend.math_demo import DemoChild
from tests.math_sim import Sim


@pytest.mark.parametrize("lang", ["hi-IN", "en-IN", "gu-IN"])
@pytest.mark.parametrize("level", [2, 3, 5])
def test_demo_child_plays_a_full_session_hands_free(level, lang):
    """Only the demo child talks; nobody clicks anything after Start. It answers right, corrects
    itself ("36 नहीं 38"), counts aloud, says "I don't know", reaches the egg and says "bas"."""
    s = Sim(level=level, lang=lang, seed=21).settle()
    child = DemoChild(lang)
    said = []
    for _ in range(40):
        if s.e.done:
            break
        assert s.e.turn in ("listening", "idle") or s.e.after_goal is not None
        line = child.line(s.e)
        if line is None:
            s.wait(1.0)
            continue
        said.append(line)
        s.wait(1.2)
        s.say(line, dur=0.4 + 0.25 * len(line.split()))
    e = s.e
    assert e.done and e.eggs >= 1 and "summary" in s.types()
    assert set(child.done) == {"right", "no", "count", "dont_know"}
    assert e.counting_on == 1 and any("show" == k for k in s.kinds())
    assert e.answers[0]["first_try"] and e.answers[1]["first_try"]  # "36 नहीं 38" is a right answer
    summ = [a for a in s.since(0) if a["type"] == "summary"][0]["summary"]
    assert summ["eggs"] >= 1 and summ["questions"] >= 4


@pytest.fixture()
def client(monkeypatch):
    for k in ("SARVAM_API_KEY", "GNANI_API_KEY"):
        monkeypatch.setenv(k, "")
    from fastapi.testclient import TestClient
    from backend.main import app
    return TestClient(app)


def test_maths_socket_starts_with_no_keys_and_opens_the_mic_by_itself(client):
    with client.websocket_connect("/ws/maths") as ws:
        ws.send_text(json.dumps({"type": "start", "level": 3, "language": "hi-IN", "mode": "mic"}))
        ready = json.loads(ws.receive_text())
        assert ready["type"] == "ready" and ready["stt"] == "browser" and ready["level"] == 3
        ws.send_text(json.dumps({"type": "live"}))
        got = [json.loads(ws.receive_text()) for _ in range(3)]
        types = [m["type"] for m in got]
        assert types[:2] == ["board", "say"]
        say = got[1]
        assert say["kind"] == "ask" and say["clips"] and say["text"]
        ws.send_text(json.dumps({"type": "audio_start", "id": say["id"]}))
        ws.send_text(json.dumps({"type": "audio_done", "id": say["id"], "last": True}))
        msgs = []
        while not any(m["type"] == "listen" for m in msgs):
            msgs.append(json.loads(ws.receive_text()))
        # the child answers by voice (the browser's recogniser posts text with no key)
        board = got[0]
        target = next(p for p in board["offer"]["paths"])["to"]
        ws.send_text(json.dumps({"type": "stt", "event": "speech_start"}))
        ws.send_text(json.dumps({"type": "stt", "event": "final", "text": str(target)}))
        seen = []
        while not any(m["type"] == "move" for m in seen):
            seen.append(json.loads(ws.receive_text()))
        assert any(m["type"] == "heard_number" and m["n"] == target for m in seen)
        mv = [m for m in seen if m["type"] == "move"][0]
        assert mv["to"] == target and mv["grow"] is True
        ws.send_text(json.dumps({"type": "stop"}))


def test_maths_socket_rejects_an_unknown_level(client):
    with client.websocket_connect("/ws/maths") as ws:
        ws.send_text(json.dumps({"type": "start", "level": 9, "language": "hi-IN"}))
        assert json.loads(ws.receive_text())["type"] == "error"


def test_level_names_and_fact_clips_need_no_key(client):
    levels = client.get("/api/maths/levels").json()["levels"]
    assert [L["id"] for L in levels] == [1, 2, 3, 4, 5] and levels[2]["hi"] == 100
    clip = client.get("/api/maths/say/hi-IN/level?level=3").json()["clips"][0]
    assert "सौ" in clip["text"]
    fact = client.get("/api/maths/say/en-IN/fact?n=27&tag=cross_ten&step=5").json()["clips"]
    assert "32" in " ".join(c["text"] for c in fact)
    assert client.get("/api/maths/say/xx-IN/level?level=1").status_code == 404


def test_reading_socket_still_works(client):
    with client.websocket_connect("/ws/session") as ws:
        ws.send_text(json.dumps({"type": "start", "text_id": "en-kite", "mode": "mic"}))
        ready = json.loads(ws.receive_text())
        assert ready["type"] == "ready" and ready["stt"] == "browser"
        ws.send_text(json.dumps({"type": "stop"}))


def test_every_kind_mynah_says_in_maths_has_a_label_on_the_page():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    src = (root / "backend/math_engine.py").read_text()
    kinds = set(re.findall(r'_say\(now, "([a-z_]+)"', src)) | {"ask", "right", "tell"}
    page = (root / "frontend/maths.js").read_text()
    assert kinds and not [k for k in kinds if not re.search(rf"^    {k}: {{", page, re.M)]


def test_page_loads_the_shared_listening_code_before_the_app():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    html = (root / "frontend/index.html").read_text()
    order = [html.index(f'src="{f}"') for f in ("voice.js", "voiceloop.js", "maths.js", "app.js")]
    assert order == sorted(order)
    app = (root / "frontend/app.js").read_text()
    loop = (root / "frontend/voiceloop.js").read_text()
    assert "async function ensureAudio()" in app and "class Resampler" in loop and "const WORKLET" in loop
    assert "class Resampler" not in app  # moved, not copied


def test_keyless_lines_are_joined_from_recorded_pieces(monkeypatch, tmp_path):
    import asyncio
    for k in ("SARVAM_API_KEY", "GNANI_API_KEY"):
        monkeypatch.setenv(k, "")
    from backend import gnani, main, math_coach
    from backend.math_engine import MathEngine
    from backend.math_puzzles import make_op
    monkeypatch.setattr(gnani, "TTS_DIR", tmp_path)
    e = MathEngine(3, "hi-IN", 1)
    part = ("m", "right", 0, {"n": 33})  # "शाबाश! यहाँ तक पहुँच गए, {n}!"
    clips = asyncio.run(main.math_clips(part, e))
    assert len(clips) == 1 and clips[0]["speak"] == "शाबाश! यहाँ तक पहुँच गए, 33!"  # nothing recorded: the browser speaks
    for text, lang, pace, pitch, temp in math_coach.all_pieces():
        if lang == "hi-IN" and text in ("शाबाश! यहाँ तक पहुँच गए,", "!", "33"):
            key = main.speech.sarvam_key(text, lang, pace, main.voice.SARVAM_VOICES[lang], pitch, temperature=temp)
            (tmp_path / f"{key}.mp3").write_bytes(b"x")
    clips = asyncio.run(main.math_clips(part, e))
    assert [c["text"] for c in clips] == ["शाबाश! यहाँ तक पहुँच गए,", "33"]  # words before + the number clip
    assert all(c["url"].startswith("/tts/") for c in clips)
    op_part = ("m", "path_first", 0, {"fruit": "mango", "op": make_op("add_10", 10)})
    clips = asyncio.run(main.math_clips(op_part, e))
    assert len(clips) == 1 and "speak" in clips[0]  # a missing piece: one voice for the whole sentence
