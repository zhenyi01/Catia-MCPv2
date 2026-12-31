"""Process-local token bucket, separate from COM queue capacity."""
from __future__ import annotations

import threading
import time


class TokenBucket:
    def __init__(self, rate: float = 30.0, burst: int = 120) -> None:
        self.rate = rate
        self.burst = burst
        self.tokens = float(burst)
        self.last = time.monotonic()
        self.lock = threading.Lock()

    def take(self) -> bool:
        with self.lock:
            now = time.monotonic()
            self.tokens = min(self.burst, self.tokens + (now - self.last) * self.rate)
            self.last = now
            if self.tokens < 1:
                return False
            self.tokens -= 1
            return True
