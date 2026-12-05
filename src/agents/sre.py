"""SRE agent: rolling P95, error/429 tracking, circuit breaker, adaptive hop throttling, fallback routing."""
from __future__ import annotations

import threading
import time
from collections import deque

from ..config import get_settings


class SreAgent:
    def __init__(self):
        s = get_settings()
        self.s = s
        self.lat: deque[float] = deque(maxlen=s.sre_window)
        self.failures = 0
        self.rate_limited = 0
        self.state = "closed"  # closed | open | half_open
        self.opened_at = 0.0
        self.hop_cap = 3
        self.use_fallback_model = False
        self.alerts: list[dict] = []
        self.forced_latency_ms = 0.0  # fault injection for drills
        self._lock = threading.Lock()
        self._on_alert = None

    def on_alert(self, fn):
        self._on_alert = fn

    # --- queries used by the graph -------------------------------------------
    def p95(self) -> float:
        with self._lock:
            xs = sorted(self.lat)
        return xs[min(len(xs) - 1, int(0.95 * len(xs)))] if xs else 0.0

    def allow(self) -> bool:
        with self._lock:
            if self.state == "open":
                if time.time() - self.opened_at >= self.s.breaker_reset_seconds:
                    self.state = "half_open"
                    return True
                return False
            return True

    def effective_hops(self, requested: int) -> int:
        return max(1, min(requested, self.hop_cap))

    # --- signals -------------------------------------------------------------
    def record(self, latency_ms: float, ok: bool = True, status: int = 200) -> None:
        alert = None
        with self._lock:
            self.lat.append(latency_ms)
            if not ok:
                self.failures += 1
                if status == 429:
                    self.rate_limited += 1
            else:
                self.failures = 0
                if self.state == "half_open":
                    self.state = "closed"
        p95 = self.p95()
        with self._lock:
            if len(self.lat) >= 5 and p95 > self.s.sre_p95_threshold_ms and self.hop_cap > 1:
                self.hop_cap = 1
                alert = {"type": "latency_p95", "detail": f"P95 {p95:.0f}ms > {self.s.sre_p95_threshold_ms:.0f}ms; max_hops throttled to 1"}
            elif len(self.lat) >= 5 and p95 < 0.6 * self.s.sre_p95_threshold_ms and self.hop_cap < 3:
                self.hop_cap = 3
            if self.rate_limited >= 2 and not self.use_fallback_model:
                self.use_fallback_model = True
                alert = {"type": "rate_limit", "detail": "HTTP 429 observed; routing to fallback model"}
            if self.failures >= self.s.breaker_failure_threshold and self.state != "open":
                self.state, self.opened_at = "open", time.time()
                alert = {"type": "circuit_open", "detail": f"{self.failures} consecutive failures; breaker opened"}
        if alert:
            alert.update(ts=time.time(), kind="sre_alert", p95_ms=p95)
            self.alerts.append(alert)
            if self._on_alert:
                self._on_alert(alert)

    def snapshot(self) -> dict:
        return {"state": self.state, "p95_ms": round(self.p95(), 1), "hop_cap": self.hop_cap, "fallback_model": self.use_fallback_model,
                "rate_limited": self.rate_limited, "recent_alerts": self.alerts[-5:]}


SRE = SreAgent()
