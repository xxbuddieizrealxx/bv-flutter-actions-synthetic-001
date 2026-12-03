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

    def test_plugin_portal_route_is_exact_and_terminal(self):
        from email.message import Message
        from urllib.request import Request

        admitted = [r for r in stage.rows("maven.tsv") if r["public_url"].startswith(stage.plugin_portal)]
        self.assertEqual(len(admitted), 5)
        for row in admitted:
            url = row["public_url"]
            item = ("maven/" + row["relative_path"], url, row["sha256"], 1)
            expected = stage.plugin_target(item)
            self.assertTrue(expected.startswith("https://plugins-artifacts.gradle.org/"))
            def redirect(handler, source, destination, code=303, normalized=None):
                headers = Message()
                headers["Location"] = destination
                return handler.redirect_request(Request(source), None, code, "See Other",
                                                headers, normalized or destination)
            handler = stage.Redirects(url, expected)
            self.assertEqual(redirect(handler, url, expected).full_url, expected)
            with self.assertRaises(stage.Safe) as second:
                redirect(handler, expected, expected)
            self.assertEqual(second.exception.category, "refused")
            self.assertEqual(handler.last_host, "plugins-artifacts.gradle.org")
            bad = [
                expected.replace("https:", "http:"),
                expected.replace("plugins-artifacts.gradle.org", "unapproved.invalid"),
                expected.replace("plugins-artifacts.gradle.org", "user@plugins-artifacts.gradle.org"),
                expected.replace("plugins-artifacts.gradle.org", "plugins-artifacts.gradle.org:443"),
                expected + ".other",
                expected + "?signature=SIGNED_URL_CANARY",
                expected + "#fragment",
                expected.replace("/" + row["sha256"] + "/", "/%2e%2e/" + row["sha256"] + "/"),
                expected.replace("/" + row["sha256"] + "/", "/../" + row["sha256"] + "/"),
                expected.removeprefix("https:"),
            ]
            for destination in bad:
                rejection = stage.Redirects(url, expected)
                with self.assertRaises(stage.Safe):
                    redirect(rejection, url, destination, normalized=expected)
                self.assertEqual(rejection.last_host, "plugins.gradle.org")
            for source, code in [(url, 302), ("https://pub.dev/source", 303)]:
                with self.assertRaises(stage.Safe):
                    redirect(stage.Redirects(url, expected), source, expected, code)
            with self.assertRaises(stage.Safe):
                redirect(stage.Redirects("https://pub.dev/source"), "https://pub.dev/source", expected)
            with self.assertRaises(stage.Safe):
                stage.check_url(expected)

    def test_plugin_route_cannot_bypass_integrity(self):
        from email.message import Message
        from urllib.request import Request

        row = next(r for r in stage.rows("maven.tsv") if r["public_url"].startswith(stage.plugin_portal))
        item = ("maven/" + row["relative_path"], row["public_url"], row["sha256"], len(self.body))
        target = stage.plugin_target(item)
        def opener(handler):
            def open_fixture(url, timeout):
                headers = Message()
                headers["Location"] = target
                handler.redirect_request(Request(url), None, 303, "See Other", headers, target)
                return io.BytesIO(self.body)
            return Mock(open=Mock(side_effect=open_fixture))
        with patch.object(stage.urllib.request, "build_opener", side_effect=opener):
            with self.assertRaises(stage.Safe) as refusal:
                stage.fetch(item)
        self.assertEqual(refusal.exception.category, "sha256-mismatch")
        self.assertEqual(refusal.exception.host, "plugins-artifacts.gradle.org")

    def test_duplicate_refused_before_request(self):
        path = stage.base / "pub/test"
        path.parent.mkdir()
        path.write_bytes(b"previous")
        self.exercise(self.body, "already-exists")
        self.assertEqual(path.read_bytes(), b"previous")


if __name__ == "__main__":
    unittest.main()
