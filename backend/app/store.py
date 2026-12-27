"""A small shared store (Upstash Redis over HTTPS) for what every visitor asks for.

The free database plan is billed by the hour it is awake, and any query keeps it awake for five
minutes. The store is billed by command instead, so open pages can be answered from it while the
database sleeps. It is optional: without it, everything uses the database.
"""

import logging
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache
from threading import Lock
from time import time
from typing import Annotated, Any

import httpx
from fastapi import Depends

from app.config import Settings, get_settings

log = logging.getLogger(__name__)
PREFIX = "terpspace:"
TIMEOUT = httpx.Timeout(4.0, connect=2.0)


class StoreError(RuntimeError):
    """The store refused a command or can't be reached. Never holds the address or token."""


class Store:
    def __init__(self, url: str, token: str, client: httpx.Client | None = None) -> None:
        self.url = url
        self._client = client or httpx.Client(timeout=TIMEOUT)
        self._headers = {"Authorization": f"Bearer {token}"}

    def _post(self, path: str, body: list) -> Any:
        try:
            response = self._client.post(self.url + path, json=body, headers=self._headers)
            reply = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            # Only the type: the message can hold the address.
            log.warning("store failed type=%s", type(exc).__name__)
            raise StoreError("the store can't be reached") from None
        if response.is_error:
            log.warning("store refused status=%d", response.status_code)
            raise StoreError("the store refused a command")
        return reply

    def run(self, *command: str | int) -> Any:
        """Run one command."""
        return self._result(self._post("", list(command)))

    def run_all(self, *commands: Sequence[str | int]) -> list[Any]:
        """Run several commands in one request, in order."""
        return [self._result(r) for r in self._post("/pipeline", [list(c) for c in commands])]

    @staticmethod
    def _result(reply: Any) -> Any:
        if not isinstance(reply, dict) or "result" not in reply:
            log.warning("store refused a command")
            raise StoreError("the store refused a command")
        return reply["result"]


class MemoryLimit:
    """Uses per key and clock hour, in this process only, so counting costs nothing."""

    def __init__(self) -> None:
        self._used: Counter = Counter()
        self._hour = 0
        self._lock = Lock()

    def allows(self, key: str, most: int) -> bool:
        hour = int(time()) // 3600
        with self._lock:
            if hour != self._hour:
                self._used.clear()
                self._hour = hour
            self._used[key] += 1
            return self._used[key] <= most

    def clear(self) -> None:
        with self._lock:
            self._used.clear()


@lru_cache(maxsize=2)
def _connect(url: str, token: str) -> Store:
    return Store(url, token)


def get_store(settings: Annotated[Settings, Depends(get_settings)]) -> Store | None:
    url, token = settings.store
    return _connect(url, token) if url and token else None
