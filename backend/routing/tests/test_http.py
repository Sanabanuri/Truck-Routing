"""The provider HTTP helper: whole-exchange deadline, size cap, no redirects."""

from __future__ import annotations

from unittest import mock

import requests
from django.test import SimpleTestCase

from routing.providers import http


class _Stream:
    """A streamed requests.Response stand-in."""

    def __init__(self, chunks, status=200, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._chunks = chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, size):
        yield from self._chunks


class HttpHelperTests(SimpleTestCase):
    def test_reads_the_body_and_parses_json(self):
        with mock.patch.object(http.requests, "request", return_value=_Stream([b'{"a":', b" 1}"])) as req:
            reply = http.get("https://example.test/x", params={"q": "1"}, deadline_s=5)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json(), {"a": 1})
        kwargs = req.call_args.kwargs
        self.assertFalse(kwargs["allow_redirects"], "redirects could reach internal hosts")
        self.assertTrue(kwargs["stream"])
        self.assertEqual(kwargs["timeout"], (5, 5))
        self.assertIn("User-Agent", kwargs["headers"])

    def test_bad_json_is_a_value_error(self):
        with mock.patch.object(http.requests, "request", return_value=_Stream([b"<html>"])):
            reply = http.post("https://example.test/x", json={"a": 1}, deadline_s=5)
        with self.assertRaises(ValueError):
            reply.json()

    def test_a_slow_body_is_cut_at_the_deadline(self):
        clock = iter([0.0, 3.0, 11.0])
        with (
            mock.patch.object(http.requests, "request", return_value=_Stream([b"a", b"b", b"c"])),
            mock.patch.object(http.time, "monotonic", side_effect=lambda: next(clock)),
            self.assertRaises(http.DeadlineExceeded) as ctx,
        ):
            http.get("https://example.test/x", deadline_s=10)
        self.assertIsInstance(ctx.exception, requests.RequestException, "callers catch RequestException")

    def test_no_time_left_fails_without_a_request(self):
        with mock.patch.object(http.requests, "request") as req, self.assertRaises(http.DeadlineExceeded):
            http.get("https://example.test/x", deadline_s=0)
        req.assert_not_called()

    def test_oversized_bodies_are_refused(self):
        with (
            mock.patch.object(http.requests, "request", return_value=_Stream([b"x" * 6, b"x" * 6])),
            self.assertRaises(http.ResponseTooLarge),
        ):
            http.get("https://example.test/x", deadline_s=5, max_bytes=10)

    def test_a_declared_oversized_body_is_refused_before_reading(self):
        stream = _Stream(iter(()), headers={"Content-Length": "999"})
        stream.iter_content = mock.Mock()
        with mock.patch.object(http.requests, "request", return_value=stream), self.assertRaises(http.ResponseTooLarge):
            http.get("https://example.test/x", deadline_s=5, max_bytes=10)
        stream.iter_content.assert_not_called()
