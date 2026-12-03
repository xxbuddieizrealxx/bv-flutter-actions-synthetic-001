import contextlib
import hashlib
import io
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.error

import stage


class LoaderTest(unittest.TestCase):
    url = "https://pub.dev/archive?signature=SIGNED_URL_CANARY"
    body = b"synthetic"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        stage.base = Path(self.temp.name)
        self.item = ("pub/test", self.url, hashlib.sha256(self.body).hexdigest(), len(self.body))

    def exercise(self, response, reason, item=None):
        opener = Mock()
        if isinstance(response, Exception):
            opener.open.side_effect = response
        else:
            opener.open.return_value = io.BytesIO(response)
        with patch.object(stage.urllib.request, "build_opener", return_value=opener):
            with self.assertRaises(stage.Safe) as failure:
                stage.fetch(item or self.item)
        self.assertEqual(opener.open.call_count, 0 if reason == "already-exists" else 1)
        self.assertEqual(failure.exception.category, reason)
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            stage.report(1, self.url, failure.exception)
        self.assertNotIn("SIGNED_URL_CANARY", stream.getvalue())
        self.assertIn('"publisher": "pub.dev"', stream.getvalue())
        return stream.getvalue()

    def test_short(self):
        self.exercise(self.body[:-1], "size-mismatch")

    def test_oversize(self):
        self.exercise(self.body + b"x", "size-mismatch")

    def test_wrong_digest(self):
        self.exercise(bytes(len(self.body)), "sha256-mismatch")

    def test_refused_redirect(self):
        with self.assertRaises(stage.Safe) as refusal:
            stage.Redirects().redirect_request(None, None, 302, None, {},
                "https://unapproved.invalid/file?signature=SIGNED_URL_CANARY")
        stream = self.exercise(refusal.exception, "refused")
        self.assertNotIn("unapproved.invalid", stream)
        self.assertIn('"http_status": 302', stream)

    def test_http_no_retry_or_raw_error(self):
        stream = self.exercise(urllib.error.HTTPError(
            self.url, 403, "RAW_ERROR_CANARY", {}, None), "http")
        self.assertNotIn("RAW_ERROR_CANARY", stream)
        self.assertIn('"http_status": 403', stream)

    def test_tls(self):
        self.exercise(urllib.error.URLError(ssl.SSLError("RAW_ERROR_CANARY")), "tls")

    def test_timeout(self):
        self.exercise(TimeoutError("RAW_ERROR_CANARY"), "timeout")

    def test_redirect_failure_reports_downstream_host(self):
        import json
        from urllib.request import Request

        redirect = "https://storage.googleapis.com/file?signature=SIGNED_URL_CANARY"
        failures = [
            (urllib.error.HTTPError(redirect, 503, "RAW_CANARY", {}, None), "http"),
            (urllib.error.URLError(ssl.SSLError("RAW_CANARY")), "tls"),
            (TimeoutError("RAW_CANARY"), "timeout"),
            (None, "refused"),
        ]
        for downstream, category in failures:
            with self.subTest(category=category):
                item = (f"pub/{category}", *self.item[1:])

                def opener(handler):
                    def open_fixture(url, timeout):
                        request = handler.redirect_request(Request(url), None, 302,
                                                           "Found", {}, redirect)
                        if downstream is None:
                            handler.redirect_request(request, None, 302, "Found", {},
                                "https://unapproved.invalid/?signature=SIGNED_URL_CANARY")
                        else:
                            raise downstream
                    return Mock(open=Mock(side_effect=open_fixture))

                with patch.object(stage.urllib.request, "build_opener", side_effect=opener):
                    with self.assertRaises(stage.Safe) as failure:
                        stage.fetch(item)
                stream = io.StringIO()
                with contextlib.redirect_stdout(stream):
                    stage.report(19, self.url, failure.exception)
                data = json.loads(stream.getvalue())
                self.assertEqual((data["dependency"], data["category"], data["publisher"]),
                                 (19, category, "storage.googleapis.com"))
                if category in {"http", "refused"}:
                    self.assertEqual(data["http_status"], 503 if category == "http" else 302)
                for canary in ("SIGNED_URL_CANARY", "RAW_CANARY", "unapproved.invalid", "https://"):
                    self.assertNotIn(canary, stream.getvalue())

    def test_duplicate_refused_before_request(self):
        path = stage.base / "pub/test"
        path.parent.mkdir()
        path.write_bytes(b"previous")
        self.exercise(self.body, "already-exists")
        self.assertEqual(path.read_bytes(), b"previous")


if __name__ == "__main__":
    unittest.main()
