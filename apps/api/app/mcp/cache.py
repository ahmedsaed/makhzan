"""A small in-process TTL cache for tool results.

The catalogue changes at most once per crawl and rebuild, so a repeated
question within a couple of minutes can have the answer it just had, and an
agent that asks the same search five times costs Meilisearch one. Per process
and bounded: the oldest entry goes when it is full.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Hashable
from typing import Any

#: Seconds each kind of answer is reused for (docs/mcp.md).
SEARCH_TTL = 120
PRODUCT_TTL = 60
TAXONOMY_TTL = 3600
SHOPS_TTL = 3600


class TTLCache:
    def __init__(self, max_entries: int = 2048) -> None:
        self.max_entries = max_entries
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()

    async def get_or_set(
        self, key: Hashable, ttl: float, produce: Callable[[], Awaitable[Any]]
    ) -> Any:
        now = time.monotonic()
        hit = self._data.get(key)
        if hit is not None and hit[0] > now:
            self._data.move_to_end(key)
            return hit[1]
        value = await produce()
        self._data[key] = (now + ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self.max_entries:
            self._data.popitem(last=False)
        return value

    def clear(self) -> None:
        self._data.clear()
