import copy
import hashlib
import unittest
from unittest.mock import call, patch

import poplegends_code4_internal as release


DATA = b"test bundle"
DIGEST = hashlib.sha256(DATA).hexdigest()
DRAFT = {"result": "ok", "releases": [{"state": "DRAFT", "codes": ["3"]}]}
IN_REVIEW = {"result": "ok", "releases": [{"state": "IN_REVIEW", "codes": ["2"]}]}
RECEIPT = {"versionCode": 4, "sha256": DIGEST}


def state(after=False):
    return (
        {"bundles": [{"versionCode": v} for v in (1, 2, 3)] + ([RECEIPT] if after else [])},
        {"tracks": [
            {"track": "production", "releases": [{"status": "completed", "versionCodes": ["2"]}]},
            {"track": "closed", "releases": []},
            {"track": "internal", "releases": [
                copy.deepcopy(release.RELEASE) if after else {"status": "draft", "versionCodes": ["3"]}
            ]},
        ]},
        {},
    )


class Code4Internal(unittest.TestCase):
    def setUp(self):
        self.patchers = {
            "DIGEST": patch.object(release, "DIGEST", DIGEST),
            "api": patch.object(release, "api"),
            "open_edit": patch.object(release, "open_edit", side_effect=["/edits/submit", "/edits/check"]),
            "upload": patch.object(release, "upload", return_value=RECEIPT),
            "inventory": patch.object(release, "inventory", side_effect=[state(), state(True), state(True)]),
            "lookup": patch.object(release, "lookup", side_effect=[
                release.PUBLISHED_2, DRAFT, release.PUBLISHED_2, release.PUBLISHED_2, release.PUBLISHED_4
            ]),
            "persist": patch.object(release, "persist"),
        }
        self.mocks = {}
        for k, p in self.patchers.items():
            self.mocks[k] = p.start()
            self.addCleanup(p.stop)

    def commit_calls(self):
        return [c for c in self.mocks["api"].call_args_list if ":commit?" in c.args[1]]

    def test_internal_only_and_published_readback(self):
        release.release(DATA, True)
        api = self.mocks["api"]
        self.assertEqual([c.args[1] for c in api.call_args_list if c.args[0] == "PUT"],
                         ["/edits/submit/tracks/internal"])
        self.assertEqual(self.commit_calls(), [call(
            "POST", "/edits/submit:commit?changesNotSentForReview=true&changesInReviewBehavior=ERROR_IF_IN_REVIEW",
            b"",
        )])
        self.assertEqual(api.call_args_list[-1], call("DELETE", "/edits/check"))
        self.assertEqual(self.mocks["persist"].call_args.args[0]["internal_lifecycle"], release.PUBLISHED_4)

    def test_default_audit_performs_no_edit(self):
        self.mocks["lookup"].side_effect = [IN_REVIEW, DRAFT]
        release.audit()
        self.assertEqual(self.mocks["lookup"].call_args_list, [call("production"), call("internal")])
        self.assertEqual(self.mocks["persist"].call_args.args[0], {
            "package": release.PKG, "read_only": True,
            "production_lifecycle": IN_REVIEW, "internal_lifecycle": DRAFT,
        })
        for name in ("api", "open_edit", "upload", "inventory"):
            self.mocks[name].assert_not_called()

    def test_clean_overview_required(self):
        with self.assertRaisesRegex(Exception, "Publishing overview"):
            release.release(DATA, False)
        self.mocks["lookup"].assert_not_called()
        self.mocks["open_edit"].assert_not_called()

    def test_refuses_in_review_before_opening_edit(self):
        self.mocks["lookup"].side_effect = [IN_REVIEW, DRAFT]
        with self.assertRaisesRegex(Exception, "outstanding review"):
            release.release(DATA, True)
        self.mocks["open_edit"].assert_not_called()

    def test_draft_without_active_artifact_still_requires_exact_bundle_in_edit(self):
        no_active = {"result": "ok", "releases": [{"state": "DRAFT", "codes": []}]}
        self.mocks["lookup"].side_effect = [release.PUBLISHED_2, no_active]
        wrong = state()
        wrong[1]["tracks"][2]["releases"][0]["versionCodes"] = ["1"]
        self.mocks["inventory"].side_effect = [wrong]
        with self.assertRaisesRegex(Exception, "Unexpected track"):
            release.release(DATA, True)
        self.mocks["upload"].assert_not_called()

    def test_refuses_lifecycle_race(self):
        self.mocks["lookup"].side_effect = [release.PUBLISHED_2, DRAFT, IN_REVIEW]
        with self.assertRaisesRegex(Exception, "before commit"):
            release.release(DATA, True)
        self.assertEqual(self.commit_calls(), [])
        self.assertEqual(self.mocks["api"].call_args, call("DELETE", "/edits/submit"))

    def test_refuses_non_internal_mutation(self):
        mutated = state(True)
        mutated[1]["tracks"][0]["releases"][0]["releaseNotes"] = [{"language": "en-US", "text": "Surprise"}]
        self.mocks["inventory"].side_effect = [state(), mutated]
        with self.assertRaisesRegex(Exception, "Non-internal inventory"):
            release.release(DATA, True)
        self.assertEqual(self.commit_calls(), [])
        self.assertEqual(self.mocks["api"].call_args, call("DELETE", "/edits/submit"))

    def test_refuses_other_active_track(self):
        unexpected = state()
        unexpected[1]["tracks"][1]["releases"] = [{"status": "completed", "versionCodes": ["1"]}]
        self.mocks["inventory"].side_effect = [unexpected]
        with self.assertRaisesRegex(Exception, "Unexpected track"):
            release.release(DATA, True)
        self.mocks["upload"].assert_not_called()
        self.assertEqual(self.commit_calls(), [])

    def test_uncertain_commit_not_retried_or_deleted(self):
        def api(method, path, *args):
            if ":commit?" in path:
                raise TimeoutError("commit result unknown")
        self.mocks["api"].side_effect = api
        with self.assertRaises(TimeoutError):
            release.release(DATA, True)
        self.assertEqual(len(self.commit_calls()), 1)
        self.assertEqual(self.mocks["open_edit"].call_count, 1)
        self.assertFalse(any(c.args[0] == "DELETE" for c in self.mocks["api"].call_args_list))

    def test_committed_does_not_imply_testers_can_install(self):
        self.mocks["lookup"].side_effect = [
            release.PUBLISHED_2, DRAFT, release.PUBLISHED_2, release.PUBLISHED_2, IN_REVIEW
        ]
        with self.assertRaisesRegex(Exception, "availability not confirmed"):
            release.release(DATA, True)
        self.assertEqual(len(self.commit_calls()), 1)
        self.assertTrue(self.mocks["persist"].call_args.args[0]["committed"])

    def test_wrong_signed_payload_fails_before_play(self):
        with self.assertRaisesRegex(Exception, "Wrong signed artifact"):
            release.release(b"wrong bundle", True)
        self.mocks["lookup"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
