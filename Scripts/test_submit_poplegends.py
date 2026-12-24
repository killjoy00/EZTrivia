import contextlib
import copy
import io
import json
import unittest
from unittest.mock import patch

import poplegends_submit as game

REQUEST = {**json.loads(game.REQUEST.read_text()), "build": "100094"}


class Apple:
    """Just enough of App Store Connect to submit one version with one purchase."""

    def __init__(self):
        self.objects = {
            "/v1/apps/" + game.APP: {"bundleId": game.BUNDLE},
            "/v1/appStoreVersionLocalizations/T": {"locale": "en-US", "description": "old", "whatsNew": None},
            "/v1/appStoreReviewDetails/R": {"contactFirstName": "a", "contactLastName": "b", "contactPhone": "1",
                                            "contactEmail": "c", "notes": "old", "demoAccountRequired": False},
        }
        self.version_state, self.sale_state, self.build_state = "PREPARE_FOR_SUBMISSION", "READY_TO_SUBMIT", "VALID"
        self.attached, self.submission, self.items, self.writes = "old", None, [], []
        self.drop_purchase = False

    def one(self, ident, **attributes):
        return {"id": ident, "attributes": attributes}

    def __call__(self, method, path, body=None, params=None):
        if method != "GET":
            self.writes.append((method, path))
            data = body["data"]
            if path == "/v1/reviewSubmissions":
                self.submission = "READY_FOR_REVIEW"
                return {"data": {"id": "S"}}
            if path == "/v1/reviewSubmissionItems":
                name = next(k for k in data["relationships"] if k != "reviewSubmission")
                if not (self.drop_purchase and name == "inAppPurchaseVersion"):
                    self.items.append({"id": name, "relationships": {name: data["relationships"][name]}})
            elif path == "/v1/reviewSubmissions/S":
                self.submission = "WAITING_FOR_REVIEW"
            elif path.endswith("/relationships/build"):
                self.attached = data["id"]
            else:
                self.objects[path].update(data["attributes"])
            return {}
        if path in self.objects:
            return {"data": {"id": path[-1], "attributes": self.objects[path]}}
        tail = path.rsplit("/", 1)[-1]
        return {"data": {
            "appStoreVersions": lambda: [
                self.one("V", platform="IOS", versionString="1.1", appStoreState=self.version_state, releaseType="MANUAL"),
                self.one("L", platform="IOS", versionString="1.0", appStoreState="READY_FOR_SALE")],
            "appStoreVersionLocalizations": lambda: [{"id": "T", "attributes": self.objects["/v1/appStoreVersionLocalizations/T"]}],
            "appStoreReviewDetail": lambda: {"id": "R", "attributes": self.objects["/v1/appStoreReviewDetails/R"]},
            "builds": lambda: [self.one("B", processingState=self.build_state, expired=False)],
            "preReleaseVersion": lambda: self.one("P", version="1.1"),
            "inAppPurchasesV2": lambda: [self.one("I", productId=game.SKU, state=self.sale_state)],
            "versions": lambda: [self.one("D", state="PREPARE_FOR_SUBMISSION")],
            "reviewSubmissions": lambda: [self.one("S", state=self.submission)] if self.submission else [],
            "items": lambda: self.items,
            "build": lambda: {"id": self.attached},
            "S": lambda: self.one("S", state=self.submission),
        }[tail]()}


class Submit(unittest.TestCase):
    def run_submit(self, apple):
        out = io.StringIO()
        with patch.object(game.store, "apple", apple), patch.object(game.time, "sleep"), contextlib.redirect_stdout(out):
            game.submit(REQUEST)
        return out.getvalue()

    def test_sends_the_version_and_purchase_together(self):
        apple = Apple()
        self.assertIn("submitted: WAITING_FOR_REVIEW", self.run_submit(apple))
        self.assertEqual({i["id"] for i in apple.items}, {"appStoreVersion", "inAppPurchaseVersion"})
        self.assertEqual(apple.attached, "B")
        self.assertEqual(apple.objects["/v1/appStoreVersionLocalizations/T"]["whatsNew"], REQUEST["whatsNew"])
        self.assertEqual(apple.writes[-1], ("PATCH", "/v1/reviewSubmissions/S"))

    def test_changes_nothing_until_everything_is_ready(self):
        for name, value in (("version_state", "WAITING_FOR_REVIEW"), ("sale_state", "MISSING_METADATA"),
                            ("build_state", "PROCESSING"), ("submission", "IN_REVIEW")):
            apple = Apple()
            setattr(apple, name, value)
            with self.subTest(name), self.assertRaises(SystemExit):
                self.run_submit(apple)
            self.assertEqual(apple.writes, [])

    def test_never_sends_the_version_without_its_purchase(self):
        apple = Apple()
        apple.drop_purchase = True
        with self.assertRaisesRegex(SystemExit, "not sent"):
            self.run_submit(apple)
        self.assertEqual(apple.submission, "READY_FOR_REVIEW")

    def test_continues_an_unsent_submission_but_not_a_strange_one(self):
        apple = Apple()
        apple.submission = "READY_FOR_REVIEW"
        apple.items = [{"id": "x", "relationships": {"appStoreVersion": {"data": {"type": "appStoreVersions", "id": "V"}}}}]
        self.run_submit(apple)
        self.assertEqual(len(apple.items), 2)
        odd = Apple()
        odd.submission = "READY_FOR_REVIEW"
        odd.items = [{"id": "x", "relationships": {"appEvent": {"data": {"type": "appEvents", "id": "E"}}}}]
        with self.assertRaisesRegex(SystemExit, "other items"):
            self.run_submit(odd)
        self.assertEqual(odd.writes, [])

    def test_request_needs_an_exact_paid_build(self):
        game.check_request(copy.deepcopy(REQUEST))
        for build in ("100093", "PENDING", ""):
            with self.assertRaisesRegex(SystemExit, "exact build"):
                game.check_request({**REQUEST, "build": build})


if __name__ == "__main__":
    unittest.main()
