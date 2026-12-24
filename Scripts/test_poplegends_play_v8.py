import copy
import hashlib
import json
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import poplegends_play_v8 as play

DATA = b"signed-reviewed-build"
SHA = hashlib.sha256(DATA).hexdigest()
LIVE = {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["7"]}]}


def inventory(done=False, production="7", digest=SHA, extra=None):
    rows = [{"versionCode": i} for i in (1, 2, 3, 6, 7)]
    if done:
        rows.append({"versionCode": 8, "sha256": digest})
    if extra:
        rows.append({"versionCode": extra})
    internal = {"status": "completed", "versionCodes": ["8"]} if done else {"status": "draft", "versionCodes": ["3"]}
    return {"bundles": rows}, {"tracks": [
        {"track": "internal", "releases": [internal]},
        {"track": "production", "releases": [{"status": "completed", "versionCodes": [production]}]}]}, {"apks": []}


class Release(unittest.TestCase):
    def run_release(self, states, before=LIVE):
        with patch.object(play, "lifecycle", return_value=before), \
                patch.object(play, "persist", side_effect=lambda x: self.saved.append(copy.deepcopy(x))), \
                patch.object(play, "open_edit", side_effect=["/edits/w", "/edits/r"]) as self.opened, \
                patch.object(play, "inventory", side_effect=states), \
                patch.object(play, "upload", return_value={"versionCode": 8, "sha256": SHA}) as self.uploaded, \
                patch.object(play, "API") as self.api:
            play.release(DATA, SHA)

    def setUp(self):
        self.saved = []

    def test_only_internal_testing_changes(self):
        self.run_release([inventory(), inventory(True), inventory(True)])
        calls = [c.args[:2] for c in self.api.call_args_list]
        self.assertEqual(calls, [
            ("PUT", "/edits/w/tracks/internal"), ("POST", "/edits/w:validate"),
            ("POST", "/edits/w:commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW"),
            ("DELETE", "/edits/r")])
        self.assertEqual(json.loads(self.api.call_args_list[0].args[2])["releases"][0]["versionCodes"], ["8"])
        self.assertTrue(self.saved[-1]["committed"] and self.saved[-1]["verified_edit"])

    def test_waits_until_the_live_release_is_published(self):
        for releases in ([{"state": "IN_REVIEW", "codes": ["7"]}], [{"state": "PUBLISHED", "codes": ["6"]}], []):
            with self.assertRaisesRegex(ValueError, "not published yet"):
                self.run_release([], {"result": "ok", "releases": releases})
            self.opened.assert_not_called()

    def test_stops_before_commit_if_anything_else_changed(self):
        for staged in (inventory(True, production="8"), inventory(True, digest="wrong"), inventory(True, extra=9)):
            with self.assertRaises(ValueError):
                self.run_release([inventory(), staged])
            self.assertFalse(any(c.args[0] == "POST" for c in self.api.call_args_list))
            self.assertEqual(self.api.call_args_list[-1].args, ("DELETE", "/edits/w"))

    def test_an_unexpected_start_uploads_nothing(self):
        with self.assertRaises(ValueError):
            self.run_release([inventory(True)])
        self.uploaded.assert_not_called()

    def test_notes_fit(self):
        self.assertLessEqual(len(play.EXPECTED["release_notes"]), 500)


class Package(unittest.TestCase):
    def test_billing_is_required_here_and_refused_elsewhere(self):
        xml = ('<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.rsm.poplegends" '
               'android:versionCode="8" android:versionName="0.30.0"><uses-sdk android:targetSdkVersion="36"/>%s'
               '<application><activity android:name=".MainActivity" android:screenOrientation="1"/></application></manifest>')
        billing = '<uses-permission android:name="com.android.vending.BILLING"/>'
        play.packaging.verify_manifest(ET.fromstring(xml % billing), play.EXPECTED)
        with self.assertRaisesRegex(ValueError, "needs Google Play billing"):
            play.packaging.verify_manifest(ET.fromstring(xml % ""), play.EXPECTED)
        with self.assertRaisesRegex(ValueError, "Unexpected manifest permissions"):
            play.packaging.verify_manifest(ET.fromstring(xml % billing), {**play.EXPECTED, "full_game": False})

    def test_store_code(self):
        good = b'registerPlugin("PopNative"); var id = "com.rsm.poplegends.fullgame";'
        play.packaging.verify_full_game(set(), good)
        for names, code in (({"base/assets/public/commerce.mjs"}, good), (set(), good + b"rewardAd"), (set(), b"")):
            with self.assertRaises(ValueError):
                play.packaging.verify_full_game(names, code)


class Google:
    """Just enough of the one-time product API."""

    def __init__(self, saved=None, refusals=0):
        self.saved, self.refusals, self.writes = saved, refusals, []

    def __call__(self, method, path, data=None):
        if method == "GET":
            if not self.saved:
                raise RuntimeError("Play GET failed (HTTP 404)")
            return self.saved
        body = json.loads(data)
        if path == "/pricing:convertRegionPrices":
            return {"convertedRegionPrices": {"US": {"regionCode": "US", "price": body["price"]}},
                    "convertedOtherRegionsPrice": {"usdPrice": body["price"], "eurPrice": body["price"]},
                    "regionVersion": {"version": "2025/03"}}
        if method == "PATCH":
            if self.refusals:
                self.refusals -= 1
                raise RuntimeError("Play PATCH failed (HTTP 400)")
            assert "version=2025%2F03" in path, path
            self.saved = body
            body["purchaseOptions"][0]["state"] = "DRAFT"
        else:
            self.saved["purchaseOptions"][0]["state"] = "ACTIVE"
        self.writes.append(method)


class Purchase(unittest.TestCase):
    def run_product(self, google):
        with patch.object(play, "API", google), patch.object(play.time, "sleep"):
            play.product()

    def test_creates_once_then_only_checks(self):
        google = Google(refusals=2)
        self.run_product(google)
        self.run_product(google)
        self.assertEqual(google.writes, ["PATCH", "POST"])

    def test_never_replaces_a_price_or_wording(self):
        google = Google()
        self.run_product(google)
        for change in (lambda p: p["listings"][0].update(title="Other"),
                       lambda p: p["purchaseOptions"][0]["regionalPricingAndAvailabilityConfigs"][0]["price"].update(units="9")):
            other = Google(copy.deepcopy(google.saved))
            change(other.saved)
            with self.assertRaisesRegex(ValueError, "not replacing it"):
                self.run_product(other)
            self.assertEqual(other.writes, [])


if __name__ == "__main__":
    unittest.main()
