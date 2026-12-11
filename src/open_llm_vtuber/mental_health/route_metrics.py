"""Process-local counts of service routing decisions."""

from threading import Lock
from time import time


class RouteMetrics:
    def __init__(self, *routes: str):
        self._counts = dict.fromkeys(routes, 0)
        self._last_route: str | None = None
        self._last_switch_at: float | None = None
        self._lock = Lock()

    def record(self, route: str) -> None:
        with self._lock:
            self._counts[route] += 1
            if route != self._last_route:
                self._last_route = route
                self._last_switch_at = time()

    def snapshot(self) -> dict:
        with self._lock:
            return {**self._counts, "last_switch_at": self._last_switch_at}
