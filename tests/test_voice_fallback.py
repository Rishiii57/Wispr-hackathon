"""When a speech provider runs out of credit, MYNAH moves to the next one instead of retrying."""
import asyncio
import json

from backend import voice


class FakeWS:
    def __init__(self, messages):
        self.messages = list(messages)

    async def recv(self):
        if not self.messages:
            import websockets
            raise websockets.ConnectionClosed(None, None)
        return json.dumps(self.messages.pop(0))


def test_quota_errors_are_recognised():
    assert voice.looks_like_quota("quota_exceeded Credits exhausted. Visit the API Dashboard")
    assert voice.looks_like_quota("sarvam tts 403: invalid api key")
    # Sarvam's real rate-limit message also mentions the subscription: still only a pause, not out of credit
    assert not voice.looks_like_quota("rate_limit_exceeded Rate limit exceeded. Visit the API Dashboard to review "
                                      "and manage your subscription.")


def test_a_provider_out_of_credit_is_skipped_for_new_sessions(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    monkeypatch.setenv("GNANI_API_KEY", "y")
    monkeypatch.setattr(voice, "_down", {})
    assert voice.stt_provider() == "sarvam"
    voice.mark_down("sarvam", "Credits exhausted")
    assert voice.stt_provider() == "gnani" and voice.tts_provider() == "gnani"
    voice.mark_down("gnani", "Credits exhausted")
    assert voice.stt_provider() == "browser" and voice.tts_provider() == "cache"  # keyless always works
    assert set(voice.describe()["unavailable"]) == {"sarvam", "gnani"}


def test_sarvam_out_of_credit_becomes_a_provider_down_event():
    s = voice.SarvamStream(FakeWS([{"event": "error", "code": "quota_exceeded",
                                    "message": "Credits exhausted.", "is_fatal": False}]), 400)
    m = asyncio.run(s.__anext__())
    assert m["type"] == "provider_down"


def test_a_rate_limit_is_not_treated_as_out_of_credit():
    s = voice.SarvamStream(FakeWS([{"event": "error", "code": "rate_limit_exceeded",
                                    "message": "Rate limit exceeded. Visit the API Dashboard to review and manage your subscription.",
                                    "is_fatal": False}]), 400)
    assert asyncio.run(s.__anext__())["type"] == "error"
