"""Tiny in-memory rate limiter, so a public link cannot burn the team's speech credits."""
import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, WebSocket


def client_ip(conn: Request | WebSocket) -> str:
    fwd = conn.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return conn.client.host if conn.client else "?"


class RateLimiter:
    """Sliding-window limits per (bucket, client IP)."""

    LIMITS = {  # bucket: (requests, per seconds)
        "tts": (int(os.environ.get("RATE_TTS", "120")), 60),    # clips that may need synthesis
        "demo": (int(os.environ.get("RATE_DEMO", "40")), 60),   # demo-child clips
        "session": (int(os.environ.get("RATE_SESSIONS", "20")), 3600),  # live sessions started
    }

    def __init__(self):
        self.hits: dict[tuple[str, str], deque] = defaultdict(deque)

    def check(self, bucket: str, ip: str) -> bool:
        n, per = self.LIMITS[bucket]
        now = time.monotonic()
        q = self.hits[(bucket, ip)]
        while q and now - q[0] > per:
            q.popleft()
        if len(q) >= n:
            return False
        q.append(now)
        return True

    def guard(self, bucket: str, request: Request) -> None:
        if not self.check(bucket, client_ip(request)):
            raise HTTPException(429, "Too many requests. Please wait a minute.")
