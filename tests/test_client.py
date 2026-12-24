"""Exercise the HTTP boundary without reading a real key or connecting to the network."""

import json
import os
import unittest
from datetime import date, datetime
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from worldpol_client import Page, RateLimitError, WorldPol, WorldPolError


def reply(payload, status=200, retry=None):
    response = Mock(status=status)
    response.read.return_value = (
        payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    )
    response.getheader.return_value = retry
    return response


def batch(rows=None, cursor=None):
    return reply({"data": rows or [], "next_cursor": cursor})


class ClientTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("worldpol_client.client.HTTPSConnection", autospec=True)
        self.host = patcher.start()
        self.addCleanup(patcher.stop)
        self.connection = self.host.return_value
        self.fetch = self.connection.getresponse
        self.send = self.connection.request
        self.api = WorldPol(key="test-only")

    def test_me_keeps_key_in_header_only(self):
        self.fetch.return_value = reply({"data": {"tier": "research", "daily": 1000}})
        with patch.dict(os.environ, WORLDPOL_API_KEY="local-only"):
            api = WorldPol(timeout=18)
        self.assertNotIn("local-only", repr(api))
        self.assertEqual(api.me()["daily"], 1000)
        self.host.assert_called_once_with("world-pol.com", timeout=18)
        self.assertEqual(self.send.call_args.args, ("GET", "/api/v1/me"))
        headers = self.send.call_args.kwargs["headers"]
        self.assertEqual(headers["Authorization"], "Bearer local-only")
        self.assertEqual(headers["Accept"], "application/json")
        self.assertTrue(headers["User-Agent"].startswith("world-pol-python/"))
        self.connection.close.assert_called_once()

    def test_missing_key_header_injection_and_unbounded_timeout(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            WorldPol()
        for bad in ("", "abc def", "x\n", "a\r\nInjected: yes", 1):
            with self.assertRaisesRegex(ValueError, "WORLDPOL_API_KEY"):
                WorldPol(key=bad)
        for bad in (0, 121, False, float("inf"), float("nan")):
            with self.assertRaisesRegex(ValueError, "timeout"):
                WorldPol(key="local-only", timeout=bad)
        self.host.assert_not_called()

    def test_institutions_and_people_accept_shared_filters(self):
        for method in (self.api.institutions, self.api.people):
            self.fetch.return_value = batch([{"id": 42}], "next")
            data = method(country="ca", institution="CA", limit=2)
            self.assertEqual(data, Page([{"id": 42}], "next"))
            target = urlsplit(self.send.call_args.args[1])
            self.assertEqual(target.path, "/api/v1/" + method.__name__)
            self.assertEqual(
                parse_qs(target.query), {"country": ["CA"], "institution": ["CA"], "limit": ["2"]}
            )

    def test_posts_accept_strings_and_dates_and_preserve_missing_counts(self):
        row = {"id": "p", "text": "Québec", "likes": None, "replies": 0, "truncated": False}
        self.fetch.return_value = batch([row])
        page = self.api.posts(
            country="CA",
            institution="CA",
            person_id=42,
            platform="instagram",
            since=date(2026, 10, 1),
            until="2026-10-31",
            cursor="a+/=b&country=US",
        )
        self.assertEqual(list(page), [row])
        target = urlsplit(self.send.call_args.args[1])
        self.assertEqual(target.path, "/api/v1/posts")
        self.assertEqual(
            parse_qs(target.query),
            {
                "country": ["CA"],
                "institution": ["CA"],
                "person_id": ["42"],
                "platform": ["instagram"],
                "since": ["2026-10-01"],
                "until": ["2026-10-31"],
                "cursor": ["a+/=b&country=US"],
            },
        )

    def test_posts_accept_each_source(self):
        for source in ("x", "vk", "telegram", "official", "website"):
            self.fetch.return_value = batch([])
            self.api.posts(platform=source)
            target = urlsplit(self.send.call_args.args[1])
            self.assertEqual(parse_qs(target.query), {"platform": [source]})

    def test_pages_are_lazy_resumable_and_bounded(self):
        self.fetch.side_effect = [batch([{"id": "a"}], "b"), batch([{"id": "b"}], "c"), batch()]
        pages = self.api.pages("posts", max_pages=2, platform="x")
        self.assertFalse(self.send.called)
        first, second = list(pages)
        self.assertEqual(first.next_cursor, "b")
        self.assertEqual(second.next_cursor, "c")
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(
            parse_qs(urlsplit(self.send.call_args.args[1]).query),
            {"platform": ["x"], "cursor": ["b"]},
        )
        last = list(self.api.pages("posts", cursor=second.next_cursor, platform="x"))
        self.assertEqual(last, [Page([], None)])
        self.assertEqual(self.send.call_count, 3)

    def test_a_cursor_cycle_is_rejected(self):
        self.fetch.side_effect = [batch(cursor="b"), batch(cursor="a")]
        with self.assertRaises(WorldPolError) as failure:
            list(self.api.pages("people", cursor="a"))
        self.assertEqual(failure.exception.code, "invalid_response")
        self.assertEqual(self.send.call_count, 2)

    def test_bad_filters_do_not_consume_quota(self):
        for bad in (
            {"country": "CAN"},
            {"institution": ""},
            {"limit": True},
            {"limit": 0},
            {"person_id": -1},
            {"cursor": 123},
            {"platform": "other"},
            {"since": "2026-02-30"},
            {"until": datetime(2026, 1, 2)},
            {"since": "2026-01-02", "until": "2026-01-01"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.api.posts(**bad)
        with self.assertRaises(ValueError):
            list(self.api.pages("https://example.org/"))
        with self.assertRaises(ValueError):
            list(self.api.pages("institutions", max_pages=0))
        self.host.assert_not_called()

    def test_rate_limiting_never_retries_or_leaks_an_error_body(self):
        self.fetch.return_value = reply(b"test-only", 429, "65")
        with self.assertRaises(RateLimitError) as failure:
            self.api.posts()
        self.assertEqual(failure.exception.retry_after, 65)
        self.assertEqual(failure.exception.status, 429)
        self.assertNotIn("test-only", str(failure.exception))
        self.send.assert_called_once()
        self.fetch.return_value.read.assert_not_called()

    def test_redirects_and_rejections_never_forward_credentials(self):
        for status, code in (
            (302, "redirect"),
            (307, "redirect"),
            (400, "invalid"),
            (401, "unauthorized"),
            (403, "forbidden"),
            (503, "unavailable"),
        ):
            self.send.reset_mock()
            self.fetch.return_value = reply(b"test-only", status, "invalid")
            with self.assertRaises(WorldPolError) as failure:
                self.api.me()
            self.assertEqual(failure.exception.status, status)
            self.assertEqual(failure.exception.code, code)
            self.assertIsNone(failure.exception.retry_after)
            self.assertNotIn("test-only", repr(failure.exception))
            self.send.assert_called_once()

    def test_invalid_service_data_is_not_interpreted_as_an_empty_result(self):
        for payload in (
            b"test-only",
            {"data": []},
            {"data": "not rows", "next_cursor": None},
            {"data": [None], "next_cursor": None},
            {"data": [], "next_cursor": 123},
        ):
            self.fetch.return_value = reply(payload)
            with self.assertRaises(WorldPolError) as failure:
                self.api.posts()
            self.assertEqual(failure.exception.code, "invalid_response")
            self.assertNotIn("test-only", str(failure.exception))

    def test_transport_errors_are_sanitised(self):
        self.send.side_effect = OSError("test-only")
        with self.assertRaises(WorldPolError) as failure:
            self.api.me()
        self.assertIsNone(failure.exception.status)
        self.assertEqual(failure.exception.code, "transport")
        self.assertNotIn("test-only", str(failure.exception))
        self.connection.close.assert_called_once()
