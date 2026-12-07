"""Resilient HTTP JSON client with TTL caching, 429 retry/backoff, and provenance logging."""

from __future__ import annotations

import datetime
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProvenanceRecord:
    source: str
    endpoint: str
    fetched_at_utc: str
    cached: bool = False


class HttpClientError(RuntimeError):
    """Raised when an HTTP request fails after retries."""

    def __init__(self, message: str, status_code: int | None = None, url: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class ResilientHttpClient:
    """Zero-dependency HTTP JSON client with in-memory TTL cache and exponential backoff."""

    def __init__(
        self,
        timeout_sec: float = 15.0,
        cache_ttl_sec: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.timeout_sec = timeout_sec
        self.cache_ttl_sec = cache_ttl_sec
        self.max_retries = max_retries
        self._cache: dict[str, tuple[float, Any, str]] = {}

    def _now_iso(self) -> str:
        return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def get_json(
        self,
        url: str,
        *,
        source: str,
        headers: dict[str, str] | None = None,
        use_cache: bool = True,
    ) -> tuple[Any, ProvenanceRecord]:
        if use_cache and url in self._cache:
            exp, cached_data, fetched_at = self._cache[url]
            if time.monotonic() < exp:
                return cached_data, ProvenanceRecord(
                    source=source,
                    endpoint=url,
                    fetched_at_utc=fetched_at,
                    cached=True,
                )

        req_headers = {
            "User-Agent": "GeckoGuard/1.0 (+https://github.com/hpower2/solana-coingecko-agent)",
            "Accept": "application/json",
        }
        if headers:
            req_headers.update(headers)

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(url, headers=req_headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    raw = resp.read().decode("utf-8")
                    data = json.loads(raw)
                    fetched_at = self._now_iso()
                    if use_cache and self.cache_ttl_sec > 0:
                        self._cache[url] = (
                            time.monotonic() + self.cache_ttl_sec,
                            data,
                            fetched_at,
                        )
                    return data, ProvenanceRecord(
                        source=source,
                        endpoint=url,
                        fetched_at_utc=fetched_at,
                        cached=False,
                    )
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="replace")[:240]
                except Exception:
                    pass
                finally:
                    exc.close()
                last_err = HttpClientError(
                    f"HTTP {exc.code} from {source}: {body}",
                    status_code=exc.code,
                    url=url,
                )
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    sleep_s = float(retry_after) if retry_after and retry_after.isdigit() else (0.8 * (2**attempt))
                    time.sleep(min(sleep_s, 6.0))
                    continue
                raise last_err from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_err = HttpClientError(f"Network/parse error from {source}: {exc}", url=url)
                if attempt < self.max_retries - 1:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise last_err from exc

        raise last_err or HttpClientError(f"Failed request to {url}", url=url)

    def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        *,
        source: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[Any, ProvenanceRecord]:
        req_headers = {
            "User-Agent": "GeckoGuard/1.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if headers:
            req_headers.update(headers)
        encoded = json.dumps(payload).encode("utf-8")

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(url, data=encoded, headers=req_headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    raw = resp.read().decode("utf-8")
                    data = json.loads(raw)
                    return data, ProvenanceRecord(
                        source=source,
                        endpoint=f"{url}#{payload.get('method', 'rpc')}",
                        fetched_at_utc=self._now_iso(),
                        cached=False,
                    )
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="replace")[:240]
                except Exception:
                    pass
                finally:
                    exc.close()
                last_err = HttpClientError(
                    f"HTTP {exc.code} from {source}: {body}",
                    status_code=exc.code,
                    url=url,
                )
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                    time.sleep(0.8 * (2**attempt))
                    continue
                raise last_err from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_err = HttpClientError(f"RPC error from {source}: {exc}", url=url)
                if attempt < self.max_retries - 1:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise last_err from exc

        raise last_err or HttpClientError(f"Failed POST to {url}", url=url)
