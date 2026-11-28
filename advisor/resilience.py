"""Resilience primitives for external retail API calls (W3 / SPEC-012, Backlog #2).

Provides a lightweight, thread-safe CircuitBreaker (`CLOSED` -> `OPEN` -> `HALF_OPEN`)
so repeated downstream 5xx/timeout outages fast-fail immediately without burning retry
latency or hammering an unhealthy dependency.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Literal

BreakerState = Literal["closed", "open", "half_open"]


class CircuitBreaker:
    """Thread-safe consecutive-failure circuit breaker with half-open probe recovery."""

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout_s: float = 30.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        self.failure_threshold = failure_threshold
        self.recovery_timeout_s = recovery_timeout_s
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._failures = 0
        self._opened_at: float | None = None
        self._state: BreakerState = "closed"

    @property
    def state(self) -> BreakerState:
        with self._lock:
            if self._state == "open" and self._opened_at is not None:
                if (self._clock() - self._opened_at) >= self.recovery_timeout_s:
                    self._state = "half_open"
            return self._state

    @property
    def failure_count(self) -> int:
        with self._lock:
            return self._failures

    def allow_request(self) -> bool:
        """Return True if a downstream call may proceed; False when OPEN (fast-fail)."""
        return self.state in ("closed", "half_open")

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._state = "closed"

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._state == "half_open" or self._failures >= self.failure_threshold:
                self._state = "open"
                self._opened_at = self._clock()

    def reset(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._state = "closed"
