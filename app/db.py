"""Supabase client singleton.

The backend uses the SERVICE-ROLE key, which bypasses Row Level Security.
Keep this key server-side only - it must never reach a browser or the agent.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Optional

import httpx
from supabase import Client, create_client

from app.config import settings

log = logging.getLogger(__name__)

# Reads are safe to replay; writes are NOT (a retried insert can double-write).
_IDEMPOTENT = frozenset({"GET", "HEAD", "OPTIONS"})

ROW_CAP = 1000        # the most rows Supabase puts in one answer


class _ResilientTransport(httpx.HTTPTransport):
    """Retry a READ whose connection died under it.

    Supabase closes a pooled connection now and then (and sends HTTP/2 GOAWAY
    under load). httpx surfaces that as RemoteProtocolError, which reached the
    shop as a bare 500 - "Your shop is recognised: Server said 500" - and could
    stall a sync. Replaying an idempotent request is the correct response;
    anything that writes is left to fail loudly rather than risk a double-post.
    """

    def handle_request(self, request):
        first = self._fetch(request)
        params = request.url.params
        want = int(params["limit"]) if params.get("limit", "").isdigit() else None
        if (request.method != "GET" or "/rest/v1/" not in request.url.path or "/rpc/" in request.url.path
                or "offset" in params or (want is not None and want <= ROW_CAP) or first.status_code not in (200, 206)
                or not first.headers.get("content-type", "").startswith("application/json")):
            return first
        first.read()
        rows = first.json()
        if not isinstance(rows, list) or len(rows) < ROW_CAP:
            return first
        return self._all_rows(request, first, rows, want)

    def _all_rows(self, request, first, rows, want):
        """Supabase returns at most 1,000 rows and says nothing about the rest. A shop with 4,000 reminders on
        record had its newest ones missing from the sweep's "when did we last write to them". Read every page here,
        so no caller can forget to. Pages need a fixed order: the caller's, with the row id to settle ties."""
        order = request.url.params.get("order")
        order = f"{order},id.asc" if order else "id.asc"

        def page(start, ordered):
            url = request.url.copy_set_param("offset", start).copy_set_param("limit", ROW_CAP)
            if ordered:
                url = url.copy_set_param("order", order)
            resp = self._fetch(httpx.Request("GET", url, headers=request.headers, extensions=request.extensions))
            resp.read()
            return resp

        again = page(0, True)
        ordered = again.status_code in (200, 206)        # a table with no id column keeps its own order
        if ordered:
            rows = again.json()
        while len(rows) % ROW_CAP == 0 and (want is None or len(rows) < want):
            resp = page(len(rows), ordered)
            if resp.status_code not in (200, 206):
                return resp                              # half a list is worse than an error
            batch = resp.json()
            if not batch:
                break
            rows.extend(batch)
        headers = {k: first.headers[k] for k in ("content-type", "content-range") if k in first.headers}
        return httpx.Response(200, headers=headers, json=rows[:want], request=request)

    def _fetch(self, request):
        attempts = 3 if request.method in _IDEMPOTENT else 1
        last = None
        for i in range(attempts):
            try:
                return super().handle_request(request)
            except (httpx.RemoteProtocolError, httpx.ConnectError,
                    httpx.ReadError, httpx.WriteError) as exc:
                last = exc
                if i + 1 < attempts:
                    log.warning("DB transport hiccup (%s %s), retry %d/%d: %s",
                                request.method, request.url.path, i + 1,
                                attempts - 1, exc)
                    time.sleep(0.15 * (i + 1))
        raise last


def _harden(client: Client) -> Client:
    """Give the DB session its own HTTP/1.1 pool with retrying reads.

    postgrest-py hardcodes http2=True, so EVERY database call in the process
    multiplexes onto a single HTTP/2 connection. Once the route handlers moved
    into FastAPI's threadpool, ~40 threads shared that one connection and
    Supabase's GOAWAY started killing whatever was in flight. HTTP/1.1 gives
    each request an independent pooled connection, so one closed connection can
    never take others down with it.
    """
    try:
        session = client.postgrest.session
        session._transport = _ResilientTransport(
            verify=True,
            http2=False,
            limits=httpx.Limits(max_connections=60, max_keepalive_connections=20),
        )
        session._mounts = {}
    except Exception:
        log.exception("could not harden the DB session - continuing with defaults")
    return client


@lru_cache
def get_client() -> Optional[Client]:
    """Return a cached Supabase client, or None if not configured.

    Returning None (instead of raising) lets the app boot for local UI /
    scheduler-wiring work before Supabase keys are filled in. Callers that
    truly need the DB should use `require_db()`.
    """
    if not settings.supabase_configured:
        log.warning("Supabase not configured - DB calls will be no-ops.")
        return None
    return _harden(create_client(settings.supabase_url,
                                 settings.supabase_service_key))


def require_db() -> Client:
    client = get_client()
    if client is None:
        raise RuntimeError(
            "Supabase is not configured. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_KEY in your environment."
        )
    return client


def together(*reads) -> list:
    """Run these reads side by side, answers in order: each one is a 0.15 second trip to the database."""
    with ThreadPoolExecutor(max_workers=len(reads)) as pool:
        return [f.result() for f in [pool.submit(r) for r in reads]]
