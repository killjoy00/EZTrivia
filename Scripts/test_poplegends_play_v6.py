import hashlib
import json
import unittest
from unittest.mock import patch

import poplegends_play_v6 as release

DATA = b"signed-reviewed-build"
SHA = hashlib.sha256(DATA).hexdigest()
CURRENT = {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["2"]}]}
AFTER = {"result": "ok", "releases": [{"state": "IN_REVIEW", "codes": ["6"]}]}


def inventory(code="2", extra_code=None, outside=False, digest=SHA):
    rows = [{"versionCode": i} for i in (1, 2, 3)]
    if code == "6":
        rows.append({"versionCode": 6, "sha256": digest})
    if extra_code:
        rows.append({"versionCode": extra_code})
    tracks = [
        {"track": "internal", "releases": [{"status": "draft", "versionCodes": ["3"],
                                             "name": "Existing internal draft" + (" changed" if outside else "")}]},
        {"track": "production", "releases": [{"status": "completed", "versionCodes": [code]}]},
    ]
    return {"bundles": rows}, {"tracks": tracks}, {"apks": []}


class Production(unittest.TestCase):
    def test_precise_main_and_scope(self):
        self.assertEqual(release.EXPECTED["source_sha"], "aa30aa17ca22f7af9e3bcae9515cb7d6757a3056")
        self.assertEqual((release.EXPECTED["track"], release.EXPECTED["version_code"]), ("production", 6))

        self.assertEqual(release.EXPECTED["version_name"], "0.28.0")
        self.assertEqual(release.EXPECTED["reviewed_tree"], "19e5576d95c8f2b25f70bac9be5269aa5c5f1aa6")

    def test_combined_archive_requires_no_ad_interfaces_or_active_commerce(self):
        self.assertTrue(release.EXPECTED["ads_removed"])
        disabled = b"export const configured=false;\n"
        release.packaging.verify_offline_commerce(disabled, ads_removed=True)
        for marker in (b"adsConfigured=false", b"rewardAd", b"privacyOptions", b"AdMob"):
            with self.subTest(marker=marker), self.assertRaisesRegex(ValueError, "omit rewarded-ad"):
                release.packaging.verify_offline_commerce(disabled + marker, ads_removed=True)
        with self.assertRaisesRegex(ValueError, "Commerce must remain disabled"):
            release.packaging.verify_offline_commerce(b"export const configured=true;", ads_removed=True)
        release.packaging.verify_offline_commerce(disabled + b"adsConfigured=false")
        with self.assertRaisesRegex(ValueError, "Legacy offline ads"):
            release.packaging.verify_offline_commerce(disabled)

    def test_formatted_commerce_source_keeps_the_same_guards(self):
        release.verify_offline_commerce(b"export const configured = false;\n", ads_removed=True)
        with self.assertRaisesRegex(ValueError, "Commerce must remain disabled"):
            release.verify_offline_commerce(b"export const configured = true;\n", ads_removed=True)
        with self.assertRaisesRegex(ValueError, "omit rewarded-ad"):
            release.verify_offline_commerce(b"export const configured = false;\nrewardAd", ads_removed=True)

    def test_archive_with_legacy_default_cannot_be_promoted(self):
        with patch.object(release.packaging, "verify"), patch.object(release.zipfile, "ZipFile") as archive:
            archive.return_value.__enter__.return_value.read.return_value = b'<meta name="pop-intro-preview" content="3">'
            with self.assertRaisesRegex(ValueError, "Missing Grove"):
                release.verify("legacy.aab", "manifest.xml")

    def test_validate_commit_readback_and_lifecycle(self):
        with patch.object(release, "lifecycle", side_effect=[CURRENT, AFTER]), \
             patch.object(release, "persist", side_effect=lambda x: snapshots.append(dict(x))), \
             patch.object(release, "open_edit", side_effect=["/edits/w", "/edits/r"]), \
             patch.object(release, "inventory", side_effect=[inventory(), inventory("6"), inventory("6")]), \
             patch.object(release, "upload", return_value={"versionCode": 6, "sha256": SHA}), \
             patch.object(release, "API") as api:
            snapshots = []
            release.promote(DATA, SHA)
        self.assertEqual([c.args[:2] for c in api.call_args_list], [
            ("PUT", "/edits/w/tracks/production"), ("POST", "/edits/w:validate"),
            ("POST", "/edits/w:commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW"),
            ("DELETE", "/edits/r")])
        staged = json.loads(api.call_args_list[0].args[2])
        self.assertEqual(staged["releases"][0]["versionCodes"], ["6"])
        self.assertTrue(snapshots[-1]["committed"] and snapshots[-1]["verified_edit"])
        self.assertEqual(snapshots[-1]["after"], AFTER)

    def test_reject_pending_or_unknown_production_without_opening_edit(self):
        for before in (AFTER, {"result": "unavailable", "releases": []}):
            with patch.object(release, "lifecycle", return_value=before), patch.object(release, "persist"), \
                 patch.object(release, "open_edit") as opened:
                with self.assertRaises(ValueError):
                    release.promote(DATA, SHA)
                opened.assert_not_called()

    def test_stop_before_commit_if_other_track_or_digest_changes(self):
        for staged in (inventory("6", outside=True), inventory("6", digest="wrong")):
            with patch.object(release, "lifecycle", return_value=CURRENT), patch.object(release, "persist"), \
                 patch.object(release, "open_edit", return_value="/edits/w"), \
                 patch.object(release, "inventory", side_effect=[inventory(), staged]), \
                 patch.object(release, "upload", return_value={"versionCode": 6, "sha256": SHA}), \
                 patch.object(release, "API") as api:
                with self.assertRaises(ValueError):
                    release.promote(DATA, SHA)
                self.assertFalse(any(call.args[0] == "POST" for call in api.call_args_list))
                self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/edits/w"))

    def test_different_bundle_or_release_stops_before_upload(self):
        for prior in (inventory("6"), inventory(extra_code=4)):
            with patch.object(release, "lifecycle", return_value=CURRENT), patch.object(release, "persist"), \
                 patch.object(release, "open_edit", return_value="/edits/w"), \
                 patch.object(release, "inventory", return_value=prior), \
                 patch.object(release, "upload") as upload, patch.object(release, "API") as api:
                with self.assertRaises(ValueError):
                    release.promote(DATA, SHA)
                upload.assert_not_called()
                api.assert_called_once_with("DELETE", "/edits/w")
