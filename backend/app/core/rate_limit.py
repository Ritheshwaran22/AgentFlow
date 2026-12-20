"""Lightweight thread-safe sliding-window HTTP rate limiter for public and API protection."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

from fastapi import Request


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding-window rate limiter with bounded bucket cleanup."""

    def __init__(self, *, window_seconds: int = 60, max_buckets: int = 10_000) -> None:
        self._window_seconds = max(1, int(window_seconds))
        self._max_buckets = max(100, int(max_buckets))
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], deque[float]] = {}

    def check(self, *, client_key: str, bucket: str, limit: int) -> RateLimitResult:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        safe_limit = max(1, int(limit))
        key = (client_key, bucket)

        with self._lock:
            self._evict_if_needed(cutoff)
            dq = self._hits.get(key)
            if dq is None:
                dq = deque()
                self._hits[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= safe_limit:
                oldest = dq[0]
                retry_after = max(1, int(self._window_seconds - (now - oldest)) + 1)
                return RateLimitResult(
                    allowed=False,
                    limit=safe_limit,
                    remaining=0,
                    retry_after_seconds=retry_after,
                )

            dq.append(now)
            return RateLimitResult(
                allowed=True,
                limit=safe_limit,
                remaining=max(0, safe_limit - len(dq)),
                retry_after_seconds=0,
            )

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _evict_if_needed(self, cutoff: float) -> None:
        if len(self._hits) < self._max_buckets:
            return
        stale_keys = [
            key
            for key, dq in self._hits.items()
            if not dq or dq[-1] <= cutoff
        ]
        for key in stale_keys:
            self._hits.pop(key, None)


def resolve_client_ip(request: Request, trusted_proxy_hosts: set[str]) -> str:
    """Resolve client IP without trusting X-Forwarded-For from untrusted direct peers."""
    direct_host = request.client.host if request.client and request.client.host else "unknown"
    if direct_host in trusted_proxy_hosts:
        forwarded_for = (request.headers.get("x-forwarded-for") or "").strip()
        if forwarded_for:
            first_hop = forwarded_for.split(",")[0].strip()
            if first_hop:
                return first_hop[:64]
    return direct_host[:64]
