import hashlib
import json
import unittest
from unittest.mock import patch

import poplegends_play_v4 as release

DATA = b"signed-reviewed-build"
SHA = hashlib.sha256(DATA).hexdigest()
CURRENT = {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["2"]}]}
AFTER = {"result": "ok", "releases": [{"state": "IN_REVIEW", "codes": ["4"]}]}


def inventory(code="2", extra_code=None, outside=False, digest=SHA):
    rows = [{"versionCode": i} for i in (1, 2, 3)]
    if code == "4":
        rows.append({"versionCode": 4, "sha256": digest})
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
        self.assertEqual(release.EXPECTED["source_sha"], "b9178d08e957323c3edc502374645e4182aded59")
        self.assertEqual((release.EXPECTED["track"], release.EXPECTED["version_code"]), ("production", 4))

    def test_validate_commit_readback_and_lifecycle(self):
        with patch.object(release, "lifecycle", side_effect=[CURRENT, AFTER]), \
             patch.object(release, "persist", side_effect=lambda x: snapshots.append(dict(x))), \
             patch.object(release, "open_edit", side_effect=["/edits/w", "/edits/r"]), \
             patch.object(release, "inventory", side_effect=[inventory(), inventory("4"), inventory("4")]), \
             patch.object(release, "upload", return_value={"versionCode": 4, "sha256": SHA}), \
             patch.object(release, "API") as api:
            snapshots = []
            release.promote(DATA, SHA)
        self.assertEqual([c.args[:2] for c in api.call_args_list], [
            ("PUT", "/edits/w/tracks/production"), ("POST", "/edits/w:validate"),
            ("POST", "/edits/w:commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW"),
            ("DELETE", "/edits/r")])
        staged = json.loads(api.call_args_list[0].args[2])
        self.assertEqual(staged["releases"][0]["versionCodes"], ["4"])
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
        for staged in (inventory("4", outside=True), inventory("4", digest="wrong")):
            with patch.object(release, "lifecycle", return_value=CURRENT), patch.object(release, "persist"), \
                 patch.object(release, "open_edit", return_value="/edits/w"), \
                 patch.object(release, "inventory", side_effect=[inventory(), staged]), \
                 patch.object(release, "upload", return_value={"versionCode": 4, "sha256": SHA}), \
                 patch.object(release, "API") as api:
                with self.assertRaises(ValueError):
                    release.promote(DATA, SHA)
                self.assertFalse(any(call.args[0] == "POST" for call in api.call_args_list))
                self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/edits/w"))

    def test_different_bundle_or_release_stops_before_upload(self):
        for prior in (inventory("4"), inventory(extra_code=5)):
            with patch.object(release, "lifecycle", return_value=CURRENT), patch.object(release, "persist"), \
                 patch.object(release, "open_edit", return_value="/edits/w"), \
                 patch.object(release, "inventory", return_value=prior), \
                 patch.object(release, "upload") as upload, patch.object(release, "API") as api:
                with self.assertRaises(ValueError):
                    release.promote(DATA, SHA)
                upload.assert_not_called()
                api.assert_called_once_with("DELETE", "/edits/w")
