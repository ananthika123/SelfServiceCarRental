"""Lightweight in-process observability metrics and security middleware helpers."""

import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any


class MetricsCollector:
    """Thread-safe request count, latency, and operational failure aggregator."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.total_requests = 0
        self.total_errors = 0
        self.total_latency_ms = 0.0
        self.status_counts: dict[str, int] = defaultdict(int)
        self.domain_counters: dict[str, int] = defaultdict(int)
        self.recent_errors: deque[dict[str, Any]] = deque(maxlen=25)

    def record(self, status_code: int, latency_ms: float) -> None:
        with self._lock:
            self.total_requests += 1
            if status_code >= 400:
                self.total_errors += 1
            self.total_latency_ms += latency_ms
            self.status_counts[str(status_code)] += 1

    def record_domain_failure(self, category: str, detail: str) -> None:
        with self._lock:
            self.domain_counters[category] += 1
            self.recent_errors.appendleft(
                {
                    "category": category,
                    "detail": detail,
                    "occurred_at": datetime.now(timezone.utc).isoformat(),
                }
            )

    def snapshot(self) -> dict:
        with self._lock:
            avg_ms = (
                round(self.total_latency_ms / self.total_requests, 2)
                if self.total_requests
                else 0.0
            )
            return {
                "total_requests": self.total_requests,
                "total_errors": self.total_errors,
                "avg_latency_ms": avg_ms,
                "status_counts": dict(self.status_counts),
                "domain_failures": dict(self.domain_counters),
                "recent_errors": list(self.recent_errors),
            }


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter keyed by client IP + path."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._buckets[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - dq[0])))
                return False, retry_after
            dq.append(now)
            return True, 0


metrics_collector = MetricsCollector()
auth_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)
unlock_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
