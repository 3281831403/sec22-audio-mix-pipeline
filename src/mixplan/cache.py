"""Bounded store for assembled request results.

The key is the full request triple: bus, score floor and limit all change the
answer, so any of them missing from the key would hand back the wrong list.
Admission and eviction are deterministic insertion order (FIFO): when the
store is at capacity a new entry first pushes the oldest resident out.  A zero
capacity store never keeps anything, which makes the behaviour reproducible
run after run instead of depending on random victim choice.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec["bus"], spec["min_score"], spec["limit"])

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity == 0:
            return
        key = self.key_of(spec)
        if key in self._data:
            self._data[key] = value
            return
        while len(self._data) >= self.capacity:
            oldest = next(iter(self._data))
            del self._data[oldest]
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
