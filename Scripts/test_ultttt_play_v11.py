import copy
import unittest
import ultttt_play_v11 as release

DIGEST = "a" * 64
REQ = {"repository": "killjoy00/Ultttt", "package_name": release.PACKAGE,
       "source_sha": release.SOURCE, "version_code": 11, "version_name": release.VERSION,
       "expected_current_production_code": 10, "production_authorized": True,
       "mode": "validate", "internal_run_id": "123", "bundle_sha256": DIGEST}
EVIDENCE = {"package": release.PACKAGE, "source_sha": release.SOURCE, "version_code": 11,
            "version_name": release.VERSION, "sha256": DIGEST, "internal": "completed",
            "production_code": 10, "run_id": "123"}

def track(code, status="completed"):
    return {"releases": [{"name": release.INTERNAL_NAME, "versionCodes": [str(code)],
                         "status": status, "releaseNotes": [{"language": "en-US", "text": "Gameplay update"}]}]}

class FakeAPI:
    def __init__(self, prod=10, internal=11, digest=DIGEST, status="completed"):
        self.production = track(prod, status)
        self.internal = track(internal)
        self.digest = digest
        self.calls = []
        self.pending = None
        self.committed = False
    def __call__(self, method, url, payload=None):
        self.calls.append((method, url, payload))
        if url == release.ROOT and method == "POST":
            return {"id": "test-edit"}
        if url.endswith("/bundles") and method == "GET":
            return {"bundles": [{"versionCode": 11, "sha256": self.digest}]}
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
        if url.endswith(":commit"):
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

    def test_promotion_requires_device_evidence_and_confirmation(self):
        req = dict(REQ, mode="promote")
        api = FakeAPI()
        with self.assertRaisesRegex(RuntimeError, "Device acceptance"):
            release.run(api, req, EVIDENCE, confirm=True)
        self.assertEqual(api.calls, [])
        req["device_acceptance"] = {"passed": True, "bundle_sha256": DIGEST,
                                     "evidence_url": "https://github.com/killjoy00/Ultttt/issues/16#issuecomment-1"}
        with self.assertRaisesRegex(RuntimeError, "confirmation"):
            release.run(api, req, EVIDENCE)
        self.assertEqual(api.calls, [])
        result = release.run(api, req, EVIDENCE, confirm=True)
        self.assertTrue(result["committed"])
        self.assertTrue(result["production_readback"])
        self.assertTrue(api.committed)
        self.assertEqual(sum(url.endswith(":commit") for _, url, _ in api.calls), 1)

    def test_wrong_source_digest_or_run_fails_before_api(self):
        for field, value in (("source_sha", "b"*40), ("bundle_sha256", "b"*64),
                             ("internal_run_id", "456"), ("production_authorized", False)):
            api = FakeAPI()
            with self.assertRaises(RuntimeError):
                release.run(api, dict(REQ, **{field: value}), EVIDENCE)
            self.assertEqual(api.calls, [])

    def test_unexpected_play_state_no_track_write(self):
        for api in (FakeAPI(prod=9), FakeAPI(internal=10), FakeAPI(digest="b"*64),
                    FakeAPI(status="inProgress"), FakeAPI(prod=12)):
            with self.assertRaises(RuntimeError):
                release.run(api, REQ, EVIDENCE)
            self.assertFalse(any(method == "PUT" for method, _, _ in api.calls))
            self.assertFalse(api.committed)

    def test_already_completed_does_not_write(self):
        api = FakeAPI(prod=11)
        result = release.run(api, REQ, EVIDENCE)
        self.assertTrue(result["already_promoted"])
        self.assertFalse(any(method == "PUT" for method, _, _ in api.calls))

    def test_validation_rejection_never_commits(self):
        class Rejected(FakeAPI):
            def __call__(self, method, url, payload=None):
                if url.endswith(":validate"):
                    raise RuntimeError("Play refused validation")
                return super().__call__(method, url, payload)
        req = dict(REQ, mode="promote", device_acceptance={"passed": True, "bundle_sha256": DIGEST,
                        "evidence_url": "https://github.com/killjoy00/Ultttt/issues/16"})
        api = Rejected()
        with self.assertRaisesRegex(RuntimeError, "refused"):
            release.run(api, req, EVIDENCE, confirm=True)
        self.assertFalse(api.committed)
        self.assertEqual(api.calls[-1][0], "DELETE")

if __name__ == "__main__":
    unittest.main()
