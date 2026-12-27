"""Single-process demo access guard and in-memory AI rate limiter."""

import secrets
import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter for a single process."""

    def __init__(self, max_requests_per_minute: int) -> None:
        self.max_requests = max_requests_per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str, *, now: float | None = None) -> bool:
        """Return True if request is within budget, False if rate-limited."""
        if self.max_requests <= 0:
            return True
        current = now if now is not None else time.monotonic()
        cutoff = current - 60.0
        bucket = self._hits[client_key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(current)
        return True


def is_billable_ai_path(path: str) -> bool:
    """Return True for endpoints that invoke billable Sarvam AI APIs."""
    return (
        path.startswith("/api/v1/ai/")
        or path == "/api/v1/compiler/compile"
        or path.endswith("/patch/preview")
        or path.endswith("/explain")
        or path.endswith("/explain-diff")
    )


def tokens_match(expected: str, provided: str | None) -> bool:
    """Constant-time token comparison."""
    if not provided:
        return False
    return secrets.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))
