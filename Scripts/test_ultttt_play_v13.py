import copy
import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
import ultttt_play_v13 as release

DIGEST = "a" * 64
FOLDER = tempfile.mkdtemp()

def picture(name, width, height):
    data = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sIIBB", 13, b"IHDR", width, height, 8, 2) + name.encode()
    Path(FOLDER, name).write_bytes(data)
    return {"file": name, "sha256": hashlib.sha256(data).hexdigest()}

LISTING = {"title": "New name", "shortDescription": "New short",
           "fullDescriptionChanges": [{"from": "No ads.", "to": "Ads."}],
           "featureGraphic": picture("banner.png", 1024, 500),
           "phoneScreenshots": [picture(f"{n}.png", 1080, 1920) for n in range(4)]}
REQ = {"repository": "killjoy00/Ultttt", "package_name": release.PACKAGE,
       "source_sha": release.SOURCE, "version_code": 13, "version_name": release.VERSION,
       "expected_current_production_code": 12, "production_authorized": True,
       "mode": "validate", "internal_run_id": "123", "bundle_sha256": DIGEST, "listing": LISTING}
EVIDENCE = {"package": release.PACKAGE, "source_sha": release.SOURCE, "version_code": 13,
            "version_name": release.VERSION, "sha256": DIGEST, "internal": "completed",
            "production_code": 12, "run_id": "123"}

def track(code, status="completed"):
    return {"releases": [{"name": release.INTERNAL_NAME, "versionCodes": [str(code)],
                         "status": status, "releaseNotes": [{"language": "en-US", "text": "Gameplay update"}]}]}

class FakeAPI:
    def __init__(self, prod=12, internal=13, digest=DIGEST, status="completed", lifecycle="PUBLISHED"):
        self.production = track(prod, status)
        self.lifecycle = lifecycle
        self.internal = track(internal)
        self.digest = digest
        self.calls = []
        self.pending = None
        self.committed = False
        self.listing = {"language": "en-US", "title": "Old", "shortDescription": "Old",
                        "fullDescription": "Play. No ads. Enjoy.", "video": "v"}
        self.pictures = {"featureGraphic": ["old"], "phoneScreenshots": ["old"]}
        self.live = copy.deepcopy((self.listing, self.pictures))
    def __call__(self, method, url, payload=None):
        self.calls.append((method, url, payload))
        if url == release.LIFECYCLE and method == "GET":
            code = self.production["releases"][0]["versionCodes"][0]
            return {"releases": [{"track": "production",
                "releaseLifecycleState": f"RELEASE_LIFECYCLE_STATE_{self.lifecycle}",
                "activeArtifacts": [{"versionCode": code}]}]}
        if "/listings/en-US" in url:
            kind = url.split("/listings/en-US")[1].strip("/").split("?")[0]
            if not kind:
                if method == "PATCH":
                    self.listing.update(payload)
                return dict(self.listing)
            if method == "DELETE":
                self.pictures[kind] = []
            if method == "POST":
                assert url.startswith(release.UPLOAD_ROOT + "/test-edit/")
                self.pictures[kind].append(hashlib.sha256(payload).hexdigest())
                return {"image": {"sha256": self.pictures[kind][-1]}}
            return {"images": [{"sha256": x} for x in self.pictures.get(kind, [])]}
        if url == release.ROOT and method == "POST":
            return {"id": "test-edit"}
        if url.endswith("/bundles") and method == "GET":
            return {"bundles": [{"versionCode": 13, "sha256": self.digest}]}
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
            self.live = copy.deepcopy((self.listing, self.pictures))
            return {}
        if method == "DELETE":
            return {}
        raise AssertionError((method, url))

class PromotionTests(unittest.TestCase):
    def test_validate_discards_edit(self):
        api = FakeAPI()
        result = release.run(api, REQ, EVIDENCE, FOLDER)
        self.assertTrue(result["validated"])
        self.assertFalse(result["committed"])
        self.assertFalse(api.committed)
        self.assertEqual(api.calls[-1][0], "DELETE")

    def test_promotion_preserves_confirmation_and_exact_production_readback(self):
        req = dict(REQ, mode="promote")
        api = FakeAPI()
        with self.assertRaisesRegex(RuntimeError, "confirmation"):
            release.run(api, req, EVIDENCE, FOLDER)
        self.assertEqual(api.calls, [])
        result = release.run(api, req, EVIDENCE, FOLDER, confirm=True)
        self.assertTrue(result["committed"])
        self.assertTrue(result["production_readback"])
        self.assertEqual(result["lifecycle_after"], [{"state": "PUBLISHED", "codes": ["13"]}])
        self.assertTrue(api.committed)
        self.assertEqual(sum(url.endswith(":commit" + release.COMMIT_OPTIONS) for _, url, _ in api.calls), 1)

    def test_listing_goes_in_the_same_commit(self):
        api = FakeAPI()
        result = release.run(api, dict(REQ, mode="promote"), EVIDENCE, FOLDER, confirm=True)
        self.assertTrue(result["listing_readback"])
        text, pictures = api.live
        self.assertEqual(text, {"language": "en-US", "title": "New name", "shortDescription": "New short",
                                "fullDescription": "Play. Ads. Enjoy.", "video": "v"})
        self.assertEqual(pictures, {"featureGraphic": [LISTING["featureGraphic"]["sha256"]],
                                    "phoneScreenshots": [p["sha256"] for p in LISTING["phoneScreenshots"]]})

    def test_changed_picture_or_description_never_commits(self):
        wrong = dict(LISTING, featureGraphic=dict(LISTING["featureGraphic"], sha256="0" * 64))
        api = FakeAPI()
        with self.assertRaisesRegex(RuntimeError, "reviewed"):
            release.run(api, dict(REQ, mode="promote", listing=wrong), EVIDENCE, FOLDER, confirm=True)
        self.assertEqual(api.calls, [])
        api = FakeAPI()
        api.listing["fullDescription"] = "Someone already edited this."
        with self.assertRaisesRegex(RuntimeError, "no longer contains"):
            release.run(api, dict(REQ, mode="promote"), EVIDENCE, FOLDER, confirm=True)
        self.assertFalse(api.committed)
        self.assertEqual(api.calls[-1][0], "DELETE")

    def test_does_not_interrupt_existing_review(self):
        api = FakeAPI(lifecycle="IN_REVIEW")
        with self.assertRaisesRegex(RuntimeError, "refusing to interrupt"):
            release.run(api, dict(REQ, mode="promote"), EVIDENCE, FOLDER, confirm=True)
        self.assertEqual(api.calls, [("GET", release.LIFECYCLE, None)])

    def test_target_already_in_review_is_not_resubmitted(self):
        api = FakeAPI(prod=13, lifecycle="IN_REVIEW")
        r = release.run(api, dict(REQ, mode="promote"), EVIDENCE, FOLDER, confirm=True)
        self.assertTrue(r["already_promoted"])
        self.assertEqual(api.calls, [("GET", release.LIFECYCLE, None)])

    def test_wrong_source_digest_or_run_fails_before_api(self):
        for field, value in (("source_sha", "b"*40), ("bundle_sha256", "b"*64),
                             ("internal_run_id", "456"), ("production_authorized", False)):
            api = FakeAPI()
            with self.assertRaises(RuntimeError):
                release.run(api, dict(REQ, **{field: value}), EVIDENCE, FOLDER)
            self.assertEqual(api.calls, [])

    def test_unexpected_play_state_no_track_write(self):
        for api in (FakeAPI(prod=9), FakeAPI(internal=12), FakeAPI(digest="b"*64),
                    FakeAPI(status="inProgress"), FakeAPI(prod=14)):
            with self.assertRaises(RuntimeError):
                release.run(api, REQ, EVIDENCE, FOLDER)
            self.assertFalse(any(method == "PUT" for method, _, _ in api.calls))
            self.assertFalse(api.committed)

    def test_already_completed_does_not_write(self):
        api = FakeAPI(prod=13)
        result = release.run(api, REQ, EVIDENCE, FOLDER)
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
            release.run(api, req, EVIDENCE, FOLDER, confirm=True)
        self.assertFalse(api.committed)
        self.assertEqual(api.calls[-1][0], "DELETE")

class RequestFiles(unittest.TestCase):
    def test_saved_requests_match_this_release(self):
        folder = Path(__file__).parents[1] / ".github"
        internal = json.loads((folder / "ultttt-android-v13-internal-request.json").read_text())
        self.assertEqual(internal["source_sha"], release.SOURCE)
        self.assertEqual((internal["version_code"], internal["version_name"]), (release.CODE, release.VERSION))
        saved = folder / "ultttt-android-v13-production-request.json"
        if saved.exists():
            request = json.loads(saved.read_text())
            release.validate_request(request, {**EVIDENCE, "sha256": request["bundle_sha256"],
                                               "run_id": request["internal_run_id"]})

if __name__ == "__main__":
    unittest.main()
