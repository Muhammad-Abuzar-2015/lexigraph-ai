"""Token-bucket rate limits per caller, held in memory (one process, which is how this app runs)."""
from __future__ import annotations

import threading
import time


class RateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[tuple[str, str], tuple[float, float]] = {}
        self._lock = threading.Lock()

    def take(self, caller: str, kind: str, per_minute: int, now: float | None = None) -> float:
        """Use one token. Returns 0 when allowed, otherwise the seconds to wait."""
        if per_minute <= 0:
            return 0.0
        now = time.monotonic() if now is None else now
        rate = per_minute / 60
        with self._lock:
            tokens, last = self._buckets.get((caller, kind), (float(per_minute), now))
            tokens = min(float(per_minute), tokens + (now - last) * rate)
            if tokens >= 1:
                self._buckets[(caller, kind)] = (tokens - 1, now)
                wait = 0.0
            else:
                self._buckets[(caller, kind)] = (tokens, now)
                wait = (1 - tokens) / rate
            if len(self._buckets) > 5000:  # forget callers whose bucket has long been full again
                self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < 120}
        return wait

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


limiter = RateLimiter()


def kind_of(method: str, path: str) -> str:
    if method == "POST" and path in {"/api/workflows", "/api/batches"}:
        return "uploads"
    return "reads" if method in {"GET", "HEAD"} else "writes"
