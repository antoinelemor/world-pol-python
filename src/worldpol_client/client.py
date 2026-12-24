"""Read WorldPol data in bounded pages, with an explicit cursor for resuming work."""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from http.client import HTTPException, HTTPSConnection
from typing import Any, Literal
from urllib.parse import urlencode

_HOST = "world-pol.com"
_ROOT = "/api/v1/"
_MAX_BYTES = 96 * 1024 * 1024
_RESOURCE = Literal["people", "institutions", "posts"]
_PLATFORMS = ("x", "bluesky", "facebook", "instagram", "vk", "telegram", "official", "website")
_Record = dict[str, Any]


class WorldPolError(RuntimeError):
    """An HTTP, transport or response error without the request headers or raw server body."""

    def __init__(
        self, code: str, message: str, *, status: int | None = None, retry_after: int | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retry_after = retry_after


class RateLimitError(WorldPolError):
    """A quota was reached. Check retry_after (seconds, if provided) before resuming."""


@dataclass(frozen=True, slots=True)
class Page:
    """One batch of records. Pass next_cursor back with the same filters to resume."""

    data: list[_Record]
    next_cursor: str | None

    def __iter__(self) -> Iterator[_Record]:
        return iter(self.data)


def _failure(status: int, retry: str | None) -> WorldPolError:
    seconds = int(retry) if retry and re.fullmatch(r"[0-9]{1,10}", retry) else None
    if status == 429:
        return RateLimitError(
            "rate_limited",
            "WorldPol quota reached. Check retry_after before making another request.",
            status=status,
            retry_after=seconds,
        )
    if 300 <= status < 400:
        return WorldPolError(
            "redirect", "WorldPol returned a redirect. Request stopped.", status=status
        )
    code, message = {
        400: ("invalid", "Check the filters, dates, cursor and page size."),
        401: ("unauthorized", "Check your WorldPol API key and its expiration date."),
        403: ("forbidden", "This key does not allow the requested operation."),
        503: ("unavailable", "The WorldPol API is temporarily unavailable."),
    }.get(status, ("http_error", f"WorldPol returned HTTP {status}."))
    return WorldPolError(code, message, status=status, retry_after=seconds)


def _positive(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{name} must be a positive integer.")


def _day(value: str | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise ValueError("Use a calendar date in YYYY-MM-DD format.")


def _invalid_response() -> WorldPolError:
    return WorldPolError("invalid_response", "Unexpected WorldPol response.", status=200)


class WorldPol:
    """Read the API with WORLDPOL_API_KEY or an explicit key and a socket timeout in seconds."""

    __slots__ = ("_key", "_timeout")

    def __init__(self, key: str | None = None, *, timeout: float = 30) -> None:
        key = os.environ.get("WORLDPOL_API_KEY") if key is None else key
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9._~-]+", key):
            raise ValueError("Set WORLDPOL_API_KEY to the key supplied by WorldPol.")
        if (
            not isinstance(timeout, (int, float))
            or isinstance(timeout, bool)
            or not 0 < timeout <= 120
            or not math.isfinite(timeout)
        ):
            raise ValueError("timeout must be greater than 0 and at most 120 seconds.")
        self._key = key
        self._timeout = timeout

    def _get(self, resource: str, **params: Any) -> _Record:
        query = urlencode({k: v for k, v in params.items() if v is not None})
        path = _ROOT + resource + ("?" + query if query else "")
        # HTTPSConnection verifies TLS and never follows redirects. Only send the
        # token to the official host, even if a response has a Location header.
        connection = HTTPSConnection(_HOST, timeout=self._timeout)
        try:
            connection.request(
                "GET",
                path,
                headers={
                    "Authorization": "Bearer " + self._key,
                    "Accept": "application/json",
                    "User-Agent": "world-pol-python/1.1.0",
                },
            )
            response = connection.getresponse()
            if response.status != 200:
                raise _failure(response.status, response.getheader("Retry-After"))
            body = response.read(_MAX_BYTES + 1)
            if len(body) > _MAX_BYTES:
                raise _invalid_response()
        except (HTTPException, OSError):
            raise WorldPolError("transport", "Unable to reach the WorldPol API.") from None
        finally:
            connection.close()

        try:
            result = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):
            raise _invalid_response() from None
        if not isinstance(result, dict) or "data" not in result:
            raise _invalid_response()
        return result

    def me(self) -> _Record:
        """Return this key's tier, quotas, usage and expiry."""
        data = self._get("me")["data"]
        if not isinstance(data, dict):
            raise _invalid_response()
        return data

    def _page(
        self,
        resource: _RESOURCE,
        country: str | None,
        institution: str | None,
        limit: int | None,
        cursor: str | None,
        **filters: Any,
    ) -> Page:
        if country is not None:
            if not isinstance(country, str) or not re.fullmatch(r"[a-zA-Z]{2}", country):
                raise ValueError("country must be a two-letter ISO code.")
            country = country.upper()
        if limit is not None:
            _positive(limit, "limit")
        for name, value in (("institution", institution), ("cursor", cursor)):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} must be a non-empty string.")
        reply = self._get(
            resource,
            country=country,
            institution=institution,
            limit=limit,
            cursor=cursor,
            **filters,
        )
        rows, following = reply["data"], reply.get("next_cursor")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise _invalid_response()
        if "next_cursor" not in reply or (
            following is not None and (not isinstance(following, str) or not following.strip())
        ):
            raise _invalid_response()
        return Page(rows, following)

    def people(
        self,
        *,
        country: str | None = None,
        institution: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> Page:
        """List people and organisations in the WorldPol directory."""
        return self._page("people", country, institution, limit, cursor)

    def institutions(
        self,
        *,
        country: str | None = None,
        institution: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> Page:
        """List institutions and their codes, in English and French."""
        return self._page("institutions", country, institution, limit, cursor)

    def posts(
        self,
        *,
        country: str | None = None,
        institution: str | None = None,
        person_id: int | None = None,
        platform: str | None = None,
        since: str | date | None = None,
        until: str | date | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> Page:
        """Read public posts. The start and end dates are inclusive UTC calendar days."""
        if person_id is not None:
            _positive(person_id, "person_id")
        if platform is not None and platform not in _PLATFORMS:
            raise ValueError("platform must be one of: " + ", ".join(_PLATFORMS) + ".")
        start, end = _day(since), _day(until)
        if start and end and start > end:
            raise ValueError("since must be on or before until.")
        return self._page(
            "posts",
            country,
            institution,
            limit,
            cursor,
            person_id=person_id,
            platform=platform,
            since=start,
            until=end,
        )

    def pages(
        self, resource: _RESOURCE, *, max_pages: int = 5, cursor: str | None = None, **filters: Any
    ) -> Iterator[Page]:
        """Read at most max_pages, preserving the filters and guarding against cursor cycles."""
        _positive(max_pages, "max_pages")
        fetch = {"institutions": self.institutions, "people": self.people, "posts": self.posts}
        if resource not in fetch:
            raise ValueError("resource must be institutions, people or posts.")
        seen = {cursor}
        for _ in range(max_pages):
            page = fetch[resource](cursor=cursor, **filters)
            cursor = page.next_cursor
            if cursor is not None and cursor in seen:
                raise _invalid_response()
            yield page
            if cursor is None:
                return
            seen.add(cursor)
