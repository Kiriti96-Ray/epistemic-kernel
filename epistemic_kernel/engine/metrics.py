"""Low-overhead telemetry counters, ring-buffer latency histograms & Prometheus export."""

from __future__ import annotations

import threading
from collections import deque
from typing import Deque, Dict, List


class LatencyHistogram:
    """Thread-safe bounded sliding window latency histogram (in microseconds)."""

    __slots__ = ("_samples", "_count", "_sum_us", "_lock")

    def __init__(self, window_size: int = 4096) -> None:
        self._samples: Deque[float] = deque(maxlen=window_size)
        self._count = 0
        self._sum_us = 0.0
        self._lock = threading.Lock()

    def observe_us(self, value_us: float) -> None:
        with self._lock:
            self._samples.append(value_us)
            self._count += 1
            self._sum_us += value_us

    def snapshot(self) -> Dict[str, float]:
        with self._lock:
            if not self._samples:
                return {"count": 0.0, "mean_us": 0.0, "p50_us": 0.0, "p95_us": 0.0, "p99_us": 0.0, "p999_us": 0.0, "max_us": 0.0}
            s = sorted(self._samples)
            n = len(s)
            return {
                "count": float(self._count),
                "mean_us": self._sum_us / self._count,
                "p50_us": _percentile(s, 0.50),
                "p95_us": _percentile(s, 0.95),
                "p99_us": _percentile(s, 0.99),
                "p999_us": _percentile(s, 0.999),
                "max_us": s[n - 1],
            }


def _percentile(sorted_vals: List[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    idx = min(n - 1, max(0, int(q * (n - 1))))
    return sorted_vals[idx]


class MetricsRegistry:
    """Aggregates counters and latency histograms across all engine shards."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: Dict[str, int] = {}
        self._histograms: Dict[str, LatencyHistogram] = {}

    def inc(self, name: str, delta: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + delta

    def observe_us(self, name: str, value_us: float) -> None:
        hist = self._histograms.get(name)
        if hist is None:
            with self._lock:
                hist = self._histograms.get(name)
                if hist is None:
                    hist = LatencyHistogram()
                    self._histograms[name] = hist
        hist.observe_us(value_us)

    def snapshot(self) -> Dict[str, object]:
        with self._lock:
            counters = dict(self._counters)
            hists = dict(self._histograms)
        return {
            "counters": counters,
            "latencies": {k: v.snapshot() for k, v in sorted(hists.items())},
        }

    def prometheus_text(self) -> str:
        """Render Prometheus exposition text format."""
        snap = self.snapshot()
        lines: List[str] = []
        for k, v in sorted(snap["counters"].items()):  # type: ignore[union-attr]
            metric = f"epistemic_{k}"
            lines.append(f"# TYPE {metric} counter")
            lines.append(f"{metric} {v}")
        for k, h in sorted(snap["latencies"].items()):  # type: ignore[union-attr]
            metric = f"epistemic_{k}_us"
            lines.append(f"# TYPE {metric} summary")
            for qlabel, qkey in (("0.5", "p50_us"), ("0.95", "p95_us"), ("0.99", "p99_us"), ("0.999", "p999_us")):
                lines.append(f'{metric}{{quantile="{qlabel}"}} {h[qkey]:.3f}')
            lines.append(f"{metric}_count {int(h['count'])}")
        return "\n".join(lines) + "\n"
