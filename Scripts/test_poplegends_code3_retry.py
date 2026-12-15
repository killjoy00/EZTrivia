import copy
import hashlib
import json
import unittest
from unittest.mock import patch

import poplegends_code3_retry as r

DATA = b"exact signed bundle"
BUNDLE = {"versionCode": 3, "sha256": hashlib.sha256(DATA).hexdigest()}


def state(code="2", production=True, extra=False, apk=False):
    bundles = [{"versionCode": 1}, {"versionCode": 2}]
    if code == "3":
        bundles.append(copy.deepcopy(BUNDLE))
    if extra:
        bundles.append({"versionCode": 4})
    tracks = [{"track": "internal", "releases": [
        {"status": "draft", "versionCodes": [code]}]}]
    tracks.append({"track": "production", "releases": [
        {"status": "completed", "versionCodes": ["2"], "name": "Existing production"}
    ] if production else []})
    return {"bundles": bundles}, {"tracks": tracks}, {"apks": [{"versionCode": 1}] if apk else []}


class Recovery(unittest.TestCase):
    def test_only_internal_draft_write_and_exact_readback(self):
        with patch.object(r, "open_edit", side_effect=["/edits/write", "/edits/read"]), \
             patch.object(r, "inventory", side_effect=[state(), state("3"), state("3")]), \
             patch.object(r, "upload", return_value=BUNDLE), \
             patch.object(r, "play_api") as api:
            r.recover(DATA)
        puts = [c.args for c in api.call_args_list if c.args[0] == "PUT"]
        self.assertEqual(len(puts), 1)
        self.assertEqual(puts[0][1], "/edits/write/tracks/internal")
        release = json.loads(puts[0][2])["releases"][0]
        self.assertEqual((release["status"], release["versionCodes"]), ("draft", ["3"]))
        commits = [c.args[1] for c in api.call_args_list if c.args[0] == "POST"]
        self.assertEqual(commits, ["/edits/write:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW"])
        self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/edits/read"))

    def test_reject_changed_inventory_before_upload(self):
        for prior in (state(production=False), state(extra=True), state(apk=True), state("3")):
            with self.subTest(prior=prior), \
                 patch.object(r, "open_edit", return_value="/edits/write"), \
                 patch.object(r, "inventory", return_value=prior), \
                 patch.object(r, "upload") as upload, patch.object(r, "play_api") as api:
                with self.assertRaises(ValueError):
                    r.recover(DATA)
                upload.assert_not_called()
                api.assert_called_once_with("DELETE", "/edits/write")

    def test_abort_before_commit_if_production_metadata_or_bundle_changes(self):
        modified_production = state("3")
        modified_production[1]["tracks"][1]["releases"][0]["name"] = "Changed"
        wrong_digest = state("3")
        wrong_digest[0]["bundles"][-1]["sha256"] = "wrong"
        for pending in (modified_production, wrong_digest):
            with self.subTest(pending=pending), \
                 patch.object(r, "open_edit", return_value="/edits/write"), \
                 patch.object(r, "inventory", side_effect=[state(), pending]), \
                 patch.object(r, "upload", return_value=BUNDLE), \
                 patch.object(r, "play_api") as api:
                with self.assertRaises(ValueError):
                    r.recover(DATA)
                self.assertFalse(any(c.args[0] == "POST" for c in api.call_args_list))
                self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/edits/write"))

    def test_readback_failure_does_not_claim_success(self):
        with patch.object(r, "open_edit", side_effect=["/edits/write", "/edits/read"]), \
             patch.object(r, "inventory", side_effect=[state(), state("3"), state("3", production=False)]), \
             patch.object(r, "upload", return_value=BUNDLE), patch.object(r, "play_api") as api:
            with self.assertRaises(ValueError):
                r.recover(DATA)
            self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/edits/read"))
