import base64
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from unittest import mock

import portfolio_numbers_access as access

PRIVATE = "PRIVATE-FIGURE-1234.56"


def quiet(fn, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args, **kwargs)
    return result, out.getvalue()


class FakeApple:
    def __init__(self, existing=(), list_status=200, post_status=201):
        self.existing, self.list_status, self.post_status, self.posts = existing, list_status, post_status, []

    def __call__(self, url, bearer=None, body=None, form=None):
        if body is not None:
            self.posts.append((url, body))
            return self.post_status, {"errors": [{"detail": PRIVATE}]}
        if "/apps?" in url:
            bundle = next(b for b in access.APPS.values() if b in url)
            return 200, {"data": [{"id": "123", "attributes": {"bundleId": bundle}}]}
        if "analyticsReportRequests" in url:
            return self.list_status, {"data": list(self.existing), "note": PRIVATE}
        return 200, {"units": PRIVATE}


class AppleTests(unittest.TestCase):
    def test_check_alone_never_writes(self):
        http = FakeApple()
        result, out = quiet(access.apple, "t", "", False, http)
        self.assertEqual(http.posts, [])
        self.assertEqual(result["ez-trivia"], "ok")
        self.assertEqual(result["sales"], "needs_id")
        self.assertNotIn(PRIVATE, out)

    def test_requests_only_missing_daily_reports(self):
        http = FakeApple()
        result, _ = quiet(access.apple, "t", "", True, http)
        self.assertEqual(len(http.posts), len(access.APPS))
        self.assertEqual(result["star-run"], "requested")
        self.assertEqual(http.posts[0][1]["data"]["attributes"], {"accessType": "ONGOING"})
        http = FakeApple(existing=[{"attributes": {"stoppedDueToInactivity": False}}])
        result, _ = quiet(access.apple, "t", "", True, http)
        self.assertEqual(http.posts, [])
        self.assertEqual(result["star-run"], "exists")

    def test_stopped_request_is_replaced(self):
        http = FakeApple(existing=[{"attributes": {"stoppedDueToInactivity": True}}])
        quiet(access.apple, "t", "", True, http)
        self.assertEqual(len(http.posts), len(access.APPS))

    def test_role_refusals_are_reported_without_the_body(self):
        result, _ = quiet(access.apple, "t", "", True, FakeApple(list_status=403))
        self.assertEqual(result["pack-one"], "denied")
        result, out = quiet(access.apple, "t", "9", True, FakeApple(post_status=403))
        self.assertEqual(result["pack-one"], "denied")
        self.assertEqual(result["sales"], "ok")
        self.assertNotIn(PRIVATE, out)


class GoogleTests(unittest.TestCase):
    def test_missing_bucket_and_live_sheets_api(self):
        result, _ = quiet(access.google, "t", "", lambda *a, **k: (404, None))
        self.assertEqual(result, {"play": "needs_id", "sheets": "ok"})

    def test_disabled_sheets_api_and_refused_bucket(self):
        def http(url, *a, **k):
            return 403, {"error": {"details": [{"reason": "SERVICE_DISABLED"}]}} if "sheets" in url else {}
        result, out = quiet(access.google, "t", "gs://bucket-name/", http)
        self.assertEqual(result, {"play": "denied", "sheets": "api_off"})
        self.assertNotIn("bucket-name", out)


class BucketTests(unittest.TestCase):
    def test_manual_input_secret_and_absence(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as event:
            json.dump({"inputs": {"play_reports_bucket": " bucket-a "}}, event)
            event.flush()
            self.assertEqual(access.reports_bucket({"GITHUB_EVENT_PATH": event.name}), "bucket-a")
            self.assertEqual(access.reports_bucket(
                {"GITHUB_EVENT_PATH": event.name, "PLAY_REPORTS_BUCKET": "bucket-b"}), "bucket-b")
        with tempfile.NamedTemporaryFile("w", suffix=".json") as event:
            json.dump({"inputs": None}, event)
            event.flush()
            self.assertEqual(access.reports_bucket({"GITHUB_EVENT_PATH": event.name}), "")
        self.assertEqual(access.reports_bucket({}), "")


class SealTests(unittest.TestCase):
    EMAIL = "robot@example.iam.gserviceaccount.com"

    def test_address_is_only_readable_with_the_private_key(self):
        with tempfile.TemporaryDirectory() as folder:
            key = folder + "/key.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                            "-out", key], check=True, capture_output=True)
            public = base64.b64encode(subprocess.run(
                ["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"],
                check=True, capture_output=True).stdout).decode()
            result, out = quiet(access.sealed_account, "t", public, lambda *a, **k: (200, {"email": self.EMAIL}))
            self.assertEqual(result, "ok")
            self.assertNotIn(self.EMAIL, out)
            sealed = base64.b64decode(out.splitlines()[0].split(": ")[1])
            opened = subprocess.run(["openssl", "pkeyutl", "-decrypt", "-inkey", key, "-pkeyopt",
                                     "rsa_padding_mode:oaep"], input=sealed, check=True, capture_output=True)
            self.assertEqual(opened.stdout.decode(), self.EMAIL)

    def test_failures_print_no_address(self):
        for key, reply in (("not base64!", (200, {"email": self.EMAIL})), ("AAAA", (200, {"email": self.EMAIL})),
                           ("AAAA", (400, None)), ("AAAA", (200, {"email": "person@example.com"}))):
            result, out = quiet(access.sealed_account, "t", key, lambda *a, **k: reply)
            self.assertEqual(result, "error")
            self.assertNotIn("@", out)


class AdMobTests(unittest.TestCase):
    CREDS = json.dumps({"client_id": "a", "client_secret": "b", "refresh_token": "c"})

    def run_with(self, scope, status=200):
        def http(url, bearer=None, body=None, form=None):
            if form:
                return 200, {"access_token": "SECRET-TOKEN", "scope": scope}
            return status, {"row": PRIVATE}
        return quiet(access.admob, self.CREDS, "pub-1", http)

    def test_scope_and_read(self):
        self.assertEqual(self.run_with("https://www.googleapis.com/auth/admob.monetization")[0], "needs_scope")
        result, out = self.run_with("https://www.googleapis.com/auth/admob.report")
        self.assertEqual(result, "ok")
        self.assertNotIn(PRIVATE, out)
        self.assertNotIn("SECRET", out)

    def test_absent_secret(self):
        self.assertEqual(quiet(access.admob, "", "pub-1")[0], "no_secret")


class OutputTests(unittest.TestCase):
    def test_only_allowlisted_words_print(self):
        with self.assertRaises(SystemExit):
            quiet(access.report, "apple sales", 200, PRIVATE)
        with self.assertRaises(SystemExit):
            quiet(access.report, PRIVATE, 200, "ok")

    def test_network_failure_has_no_detail(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError(PRIVATE)):
            self.assertEqual(access.call("https://example.invalid"), (0, None))


if __name__ == "__main__":
    unittest.main()
