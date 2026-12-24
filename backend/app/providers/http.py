import logging
import time

import httpx

from app.providers.base import ProviderError

log = logging.getLogger(__name__)
USER_AGENT = "terpspace-ingestion/0.1"
RETRYABLE = {429, 500, 502, 503, 504}
MAX_WAIT_SECONDS = 30.0


def make_client(base_url: str) -> httpx.Client:
    return httpx.Client(
        base_url=base_url,
        timeout=httpx.Timeout(30.0, connect=10.0),
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )


def get(
    client: httpx.Client,
    path: str,
    params: dict[str, str | int] | None = None,
    attempts: int = 4,
    backoff: float = 1.0,
) -> httpx.Response:
    """GET with retries for transient failures, honouring Retry-After."""
    for attempt in range(1, attempts + 1):
        wait = min(backoff * 2 ** (attempt - 1), MAX_WAIT_SECONDS)
        try:
            response = client.get(path, params=params)
            if response.status_code == 200:
                return response
            reason = f"HTTP {response.status_code}"
            if response.status_code not in RETRYABLE:
                raise ProviderError(f"{path}: {reason}")
            retry_after = response.headers.get("retry-after", "")
            if retry_after.isdigit():
                wait = min(float(retry_after), MAX_WAIT_SECONDS)
        except httpx.TransportError as exc:
            reason = type(exc).__name__
        if attempt < attempts:
            log.warning("retrying path=%s attempt=%d reason=%s", path, attempt, reason)
            time.sleep(wait)
    raise ProviderError(f"{path}: {reason} after {attempts} attempts")
