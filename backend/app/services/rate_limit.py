"""Limitador simples por usuário em memória (janela deslizante).

Suficiente com um único processo da API. Com vários processos/servidores,
troque por um estado compartilhado (Redis ou tabela no PostgreSQL).
"""

from __future__ import annotations

from collections import defaultdict, deque
import threading
import time


class SlidingWindowLimiter:
    def __init__(self, max_events: int, window_seconds: float) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events: dict[object, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: object) -> bool:
        now = time.monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] > self.window_seconds:
                events.popleft()
            if len(events) >= self.max_events:
                return False
            events.append(now)
            return True
