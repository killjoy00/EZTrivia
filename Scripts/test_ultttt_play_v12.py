import copy
import unittest
import ultttt_play_v12 as release

DIGEST = "a" * 64
REQ = {"repository": "killjoy00/Ultttt", "package_name": release.PACKAGE,
       "source_sha": release.SOURCE, "version_code": 12, "version_name": release.VERSION,
       "expected_current_production_code": 10, "production_authorized": True,
       "mode": "validate", "internal_run_id": "123", "bundle_sha256": DIGEST}
EVIDENCE = {"package": release.PACKAGE, "source_sha": release.SOURCE, "version_code": 12,
            "version_name": release.VERSION, "sha256": DIGEST, "internal": "completed",
            "production_code": 10, "run_id": "123"}

def track(code, status="completed"):
    return {"releases": [{"name": release.INTERNAL_NAME, "versionCodes": [str(code)],
                         "status": status, "releaseNotes": [{"language": "en-US", "text": "Gameplay update"}]}]}

class FakeAPI:
    def __init__(self, prod=10, internal=12, digest=DIGEST, status="completed", lifecycle="PUBLISHED"):
        self.production = track(prod, status)
        self.lifecycle = lifecycle
        self.internal = track(internal)
        self.digest = digest
        self.calls = []
        self.pending = None
        self.committed = False
    def __call__(self, method, url, payload=None):
        self.calls.append((method, url, payload))
        if url == release.LIFECYCLE and method == "GET":
            code = self.production["releases"][0]["versionCodes"][0]
            return {"releases": [{"track": "production",
                "releaseLifecycleState": f"RELEASE_LIFECYCLE_STATE_{self.lifecycle}",
                "activeArtifacts": [{"versionCode": code}]}]}
        if url == release.ROOT and method == "POST":
            return {"id": "test-edit"}
        if url.endswith("/bundles") and method == "GET":
            return {"bundles": [{"versionCode": 12, "sha256": self.digest}]}
        if url.endswith("/tracks/internal") and method == "GET":
            return self.internal
        if url.endswith("/tracks/production"):
            if method == "GET":
                return self.production
            if method == "PUT":
                self.pending = payload
                return {}
        if url.endswith(":validate"):
            return {}
        if url.endswith(":commit" + release.COMMIT_OPTIONS):
            self.production = self.pending
            self.committed = True
            return {}
        if method == "DELETE":
            return {}
        raise AssertionError((method, url))

class PromotionTests(unittest.TestCase):
    def test_validate_discards_edit(self):
        api = FakeAPI()
        result = release.run(api, REQ, EVIDENCE)
        self.assertTrue(result["validated"])
        self.assertFalse(result["committed"])
        self.assertFalse(api.committed)
        self.assertEqual(api.calls[-1][0], "DELETE")

    def test_promotion_preserves_confirmation_and_exact_production_readback(self):
        req = dict(REQ, mode="promote")
        api = FakeAPI()
        with self.assertRaisesRegex(RuntimeError, "confirmation"):
            release.run(api, req, EVIDENCE)
        self.assertEqual(api.calls, [])
        result = release.run(api, req, EVIDENCE, confirm=True)
        self.assertTrue(result["committed"])
        self.assertTrue(result["production_readback"])
        self.assertEqual(result["lifecycle_after"], [{"state": "PUBLISHED", "codes": ["12"]}])
        self.assertTrue(api.committed)
        self.assertEqual(sum(url.endswith(":commit" + release.COMMIT_OPTIONS) for _, url, _ in api.calls), 1)

    def test_does_not_interrupt_existing_review(self):
        api = FakeAPI(lifecycle="IN_REVIEW")
        with self.assertRaisesRegex(RuntimeError, "refusing to interrupt"):
            release.run(api, dict(REQ, mode="promote"), EVIDENCE, confirm=True)
        self.assertEqual(api.calls, [("GET", release.LIFECYCLE, None)])

    def test_target_already_in_review_is_not_resubmitted(self):
        api = FakeAPI(prod=12, lifecycle="IN_REVIEW")
        r = release.run(api, dict(REQ, mode="promote"), EVIDENCE, confirm=True)
        self.assertTrue(r["already_promoted"])
        self.assertEqual(api.calls, [("GET", release.LIFECYCLE, None)])

    def test_wrong_source_digest_or_run_fails_before_api(self):
        for field, value in (("source_sha", "b"*40), ("bundle_sha256", "b"*64),
                             ("internal_run_id", "456"), ("production_authorized", False)):
            api = FakeAPI()
            with self.assertRaises(RuntimeError):
                release.run(api, dict(REQ, **{field: value}), EVIDENCE)
            self.assertEqual(api.calls, [])

    def test_unexpected_play_state_no_track_write(self):
        for api in (FakeAPI(prod=9), FakeAPI(internal=10), FakeAPI(digest="b"*64),
                    FakeAPI(status="inProgress"), FakeAPI(prod=13)):
            with self.assertRaises(RuntimeError):
                release.run(api, REQ, EVIDENCE)
            self.assertFalse(any(method == "PUT" for method, _, _ in api.calls))
            self.assertFalse(api.committed)

    def test_already_completed_does_not_write(self):
        api = FakeAPI(prod=12)
        result = release.run(api, REQ, EVIDENCE)
        self.assertTrue(result["already_promoted"])
        self.assertFalse(any(method == "PUT" for method, _, _ in api.calls))

    def test_validation_rejection_never_commits(self):
        class Rejected(FakeAPI):
            def __call__(self, method, url, payload=None):
                if url.endswith(":validate"):
                    raise RuntimeError("Play refused validation")
                return super().__call__(method, url, payload)
        req = dict(REQ, mode="promote")
        api = Rejected()
        with self.assertRaisesRegex(RuntimeError, "refused"):
            release.run(api, req, EVIDENCE, confirm=True)
        self.assertFalse(api.committed)
        self.assertEqual(api.calls[-1][0], "DELETE")

if __name__ == "__main__":
    unittest.main()
