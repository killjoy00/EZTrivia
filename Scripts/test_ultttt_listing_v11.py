import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import ultttt_listing_v11 as listing_tool
from ultttt_identity import ORIGINAL, PROPOSED, is_app_store_name

LISTING = {
    "en-US": {"appName": PROPOSED, "subtitle": "Super 9-Board Online Strategy",
              "keywords": "noughts,crosses,ttt", "description": "US"},
    "en-GB": {"appName": "Ultimate Noughts & Crosses", "subtitle": "Super 9-Board Online Strategy",
              "keywords": "tic,tac,toe", "description": "UK"},
}
REQUEST = {"repository": "killjoy00/Ultttt", "bundleID": "com.killjoy00.ultttt",
           "version": "1.1", "ownerApproved": True, "sha": "a" * 40}


class FakeApple:
    """Just enough of the API to check which records are written."""

    def __init__(self, name=ORIGINAL, state="PREPARE_FOR_SUBMISSION"):
        self.writes = []
        self.name, self.state = name, state
        self.rows = {
            "appInfoLocalizations": [{"id": "i-us", "attributes": {
                "locale": "en-US", "name": ORIGINAL, "subtitle": "old", "privacyPolicyUrl": "https://p"}}],
            "appStoreVersionLocalizations": [{"id": "v-us", "attributes": {
                "locale": "en-US", "keywords": "old", "description": "old", "supportUrl": "https://s"}}],
        }

    def __call__(self, method, path, body=None, params=None):
        parts = path.strip("/").split("/")
        if method != "GET":
            self.writes.append((method, parts[1]))
        if path == "/v1/apps":
            return {"data": [{"id": listing_tool.APP, "attributes": {
                "bundleId": listing_tool.BUNDLE, "name": self.name}}]}
        if path.endswith("/appStoreVersions"):
            return {"data": [
                {"id": "live", "attributes": {"platform": "IOS", "versionString": "1.0.2", "appStoreState": "READY_FOR_SALE"}},
                {"id": "draft", "attributes": {"platform": "IOS", "versionString": "1.1", "appStoreState": self.state}}]}
        if path.endswith("/appInfos"):
            return {"data": [{"id": "live", "attributes": {"state": "READY_FOR_DISTRIBUTION"}},
                             {"id": "info", "attributes": {"state": "PREPARE_FOR_SUBMISSION"}}]}
        if method == "POST":
            row = {"id": "new-" + parts[1], "attributes": dict(body["data"]["attributes"])}
            self.rows[parts[1]].append(row)
            return {"data": row}
        if len(parts) == 4:
            return {"data": copy.deepcopy(self.rows[parts[3]])}
        row = next(r for r in self.rows[parts[1]] if r["id"] == parts[2])
        if method == "PATCH":
            row["attributes"].update(body["data"]["attributes"])
        return {"data": copy.deepcopy(row)}


class ListingTests(unittest.TestCase):
    def test_request_needs_owner_approval_and_exact_identity(self):
        listing_tool.check_request(REQUEST)
        for key, bad in (("ownerApproved", False), ("ownerApproved", "true"), ("version", "1.0.2"),
                         ("bundleID", "other"), ("repository", "other"), ("sha", "main")):
            with self.assertRaises(RuntimeError):
                listing_tool.check_request({**REQUEST, key: bad})

    def test_listing_limits(self):
        listing_tool.check_listing(LISTING)
        for locale, key, bad in (("en-US", "appName", "x" * 31), ("en-US", "subtitle", "x" * 31),
                                 ("en-US", "keywords", "noughts,xo"), ("en-US", "keywords", "a" * 101),
                                 ("en-US", "keywords", "ttt,ttt"), ("en-US", "keywords", "super,ttt"),
                                 ("en-US", "keywords", "ttt, oxo"), ("en-US", "appName", "Another Name")):
            changed = copy.deepcopy(LISTING)
            changed[locale][key] = bad
            with self.assertRaises(RuntimeError):
                listing_tool.check_listing(changed)

    def test_writes_only_listing_text_and_is_repeatable(self):
        apple = FakeApple()
        listing_tool.apply(apple, LISTING)
        self.assertEqual({kind for _, kind in apple.writes},
                         {"appInfoLocalizations", "appStoreVersionLocalizations"})
        uk = apple.rows["appInfoLocalizations"][1]["attributes"]
        self.assertEqual((uk["name"], uk["privacyPolicyUrl"]), ("Ultimate Noughts & Crosses", "https://p"))
        self.assertEqual(apple.rows["appStoreVersionLocalizations"][1]["attributes"]["supportUrl"], "https://s")
        apple.writes.clear()
        apple.name = PROPOSED
        listing_tool.apply(apple, LISTING)
        self.assertEqual(apple.writes, [])

    def test_refuses_wrong_app_name_or_locked_version(self):
        for fake in (FakeApple(name="Something else"), FakeApple(state="WAITING_FOR_REVIEW")):
            with self.assertRaises(RuntimeError):
                listing_tool.apply(fake, LISTING)
            self.assertEqual(fake.writes, [])

    def test_known_names(self):
        self.assertTrue(is_app_store_name(ORIGINAL) and is_app_store_name(PROPOSED))
        self.assertFalse(is_app_store_name("Ultimate Tic Tac Toe") or is_app_store_name(None))


if __name__ == "__main__":
    unittest.main()
