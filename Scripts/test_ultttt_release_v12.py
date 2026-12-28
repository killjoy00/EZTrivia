from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import ultttt_release_v11 as shared
import ultttt_release_v12 as release
from test_ultttt_listing_v11 import LISTING
from test_ultttt_release_v11 import FakeApple as Base

shared.SAMPLE_WAIT = 0
REQUEST = {"repository": "killjoy00/Ultttt", "bundleID": release.BUNDLE, "version": "1.2", "sha": "a" * 40,
           "ownerApproved": True, "stage": "draft", "build": "100021", "screenshotsRun": "5"}
FULL = {**{k: {**v, "whatsNew": "New " + k} for k, v in LISTING.items() if k in release.LOCALES},
        "addedScreenshot": {"scene": "puzzle", "title": "T", "position": 4}}
OLD = ["nearwin.png", "board.png", "online.png", "computer.png"]


class FakeApple(Base):
    """1.1 is live in both languages, with four pictures in every set."""

    def __init__(self):
        super().__init__(live="1.1")
        self.add("appInfoLocalizations", {"locale": "en-GB", "name": "UK", "privacyPolicyUrl": "p"}, "info")

    def __call__(self, method, path, body=None, params=None):
        if path.endswith("/preReleaseVersion"):
            return {"data": {"id": "pre", "attributes": {"version": "1.2"}}}
        if (method, path) == ("POST", "/v1/appStoreVersions"):  # Apple copies the live listing.
            self.writes.append((method, "appStoreVersions"))
            row = self.add("appStoreVersions", {**body["data"]["attributes"], "appStoreState": "PREPARE_FOR_SUBMISSION"})
            for locale in release.LOCALES:
                text = self.add("appStoreVersionLocalizations", {"locale": locale, "supportUrl": "s"}, row["id"])
                for kind in release.SETS.values():
                    group = self.add("appScreenshotSets", {"screenshotDisplayType": kind}, text["id"])
                    for name in OLD:
                        self.add("appScreenshots", {"fileName": name, "sourceFileChecksum": "x"}, group["id"])
            return {"data": row}
        return super().__call__(method, path, body, params)


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.images = folder.name
        for locale in release.LOCALES:
            for device in release.SETS:
                file = Path(self.images, locale, device, release.PICTURE)
                file.parent.mkdir(parents=True)
                file.write_bytes(f"{locale}{device}".encode())
        self.apple, self.puts = FakeApple(), []
        self.store = shared.Store(self.apple, lambda operation, blob: self.puts.append(blob), release.VERSION)

    def draft(self):
        release.make_draft(self.store, REQUEST, FULL, self.images)

    def names(self):
        return [[s["attributes"]["fileName"] for s in self.apple.rows("appScreenshots", g["id"])]
                for g in self.apple.rows("appScreenshotSets")]

    def test_request_must_be_exact_and_approved(self):
        release.check_request(REQUEST)
        for key, bad in (("ownerApproved", False), ("version", "1.1"), ("stage", "price"), ("sha", "main"),
                         ("build", ""), ("bundleID", "x"), ("screenshotsRun", "")):
            with self.assertRaises(RuntimeError, msg=key):
                release.check_request({**REQUEST, key: bad})

    def test_draft_adds_one_picture_and_changes_no_price_or_purchase(self):
        self.draft()
        self.assertEqual(self.names(), [OLD[:3] + [release.PICTURE] + OLD[3:]] * 4)
        version = next(r for r in self.apple.t["appStoreVersions"] if r["attributes"]["versionString"] == "1.2")
        self.assertEqual(version["attributes"]["releaseType"], "AFTER_APPROVAL")
        self.assertEqual({t["attributes"]["locale"]: t["attributes"]["whatsNew"]
                          for t in self.apple.rows("appStoreVersionLocalizations", version["id"])},
                         {"en-US": "New en-US", "en-GB": "New en-GB"})
        self.assertEqual(self.apple.build, "b1")
        self.assertTrue(self.apple.rows("gameCenterAppVersions", version["id"])[0]["attributes"]["enabled"])
        self.assertFalse([w for w in self.apple.writes if "inAppPurchase" in w[1] or w[0] == "DELETE"])
        self.assertNotIn("reviewSubmissions", self.apple.t)
        self.apple.writes.clear()
        self.draft()
        self.assertEqual((self.apple.writes, len(self.puts)), ([], 4))

    def test_a_retaken_picture_replaces_only_itself(self):
        self.draft()
        Path(self.images, "en-GB", "ipad", release.PICTURE).write_bytes(b"retaken")
        self.apple.writes.clear()
        self.draft()
        self.assertEqual(self.names(), [OLD[:3] + [release.PICTURE] + OLD[3:]] * 4)
        self.assertEqual([w[0] for w in self.apple.writes].count("DELETE"), 1)

    def test_draft_stops_before_writing_when_a_picture_is_missing(self):
        Path(self.images, "en-GB", "ipad", release.PICTURE).unlink()
        with self.assertRaises(RuntimeError):
            self.draft()
        self.assertEqual(self.apple.writes, [])

    def test_submit_sends_only_the_version_once(self):
        with self.assertRaises(RuntimeError):
            release.submit(self.store, REQUEST)
        self.draft()
        release.submit(self.store, REQUEST)
        items = self.apple.t["reviewSubmissionItems"]
        self.assertEqual([list(i["relationships"]) for i in items], [["reviewSubmission", "appStoreVersion"]])
        self.assertEqual(self.apple.t["reviewSubmissions"][0]["attributes"]["state"], "WAITING_FOR_REVIEW")
        with self.assertRaises(RuntimeError):
            release.submit(self.store, REQUEST)
        self.assertEqual(len(self.apple.t["reviewSubmissions"]), 1)


if __name__ == "__main__":
    unittest.main()
