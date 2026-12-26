import copy
import csv
import io
import json
import unittest
from unittest.mock import patch

import poplegends_production_v8 as prod

OLD = {"language": "en-US", "title": "Pop Legends", "shortDescription": "s", "fullDescription": prod.OLD_OPENING + "..."}


class Play:
    """Just enough of Google Play: one saved state, and one open edit."""

    def __init__(self, text=None, break_edit=None):
        self.saved = {"internal": ["8"], "production": ["7"], "listing": {**OLD, **({"fullDescription": text} if text else {})}}
        self.edit, self.break_edit, self.calls = None, break_edit, []

    def open(self):
        self.edit = copy.deepcopy(self.saved)
        return "/edits/e"

    def inventory(self, _):
        return ({"bundles": [{"versionCode": c} for c in prod.CODES]},
                {"tracks": [{"track": t, "releases": [{"status": "completed", "versionCodes": self.edit[t]}]}
                            for t in ("internal", "production")]}, {})

    def __call__(self, method, path, data=None):
        if method != "GET":
            self.calls.append(method + " " + path.split("?")[0].removeprefix("/edits/e"))
        if method == "PUT":
            self.edit["production"] = json.loads(data)["releases"][0]["versionCodes"]
        elif method == "PATCH":
            self.edit["listing"].update(json.loads(data))
            if self.break_edit:
                self.break_edit(self.edit)
        elif ":commit" in path:
            self.saved = self.edit
        return copy.deepcopy(self.edit["listing"]) if method == "GET" else {}


class Release(unittest.TestCase):
    def run_release(self, google):
        with patch.object(prod, "API", google), patch.object(prod, "open_edit", google.open), \
                patch.object(prod, "inventory", google.inventory), patch.object(prod, "ready"), \
                patch.object(prod.play, "lifecycle", return_value={}), patch("builtins.print"):
            prod.release()

    def test_releases_and_updates_the_description_together(self):
        google = Play()
        self.run_release(google)
        self.assertEqual(google.saved, {"internal": ["8"], "production": ["8"],
                                        "listing": {**OLD, "fullDescription": prod.DESCRIPTION}})
        self.assertEqual(google.calls, ["PUT /tracks/production", "PATCH /listings/en-US", "POST :validate",
                                        "POST :commit", "DELETE "])

    def test_saves_nothing_if_anything_unexpected_changes(self):
        def renamed(edit): edit["listing"]["title"] = "Other"
        def moved(edit): edit["internal"] = ["7"]
        for google in (Play(text="My own words"), Play(break_edit=renamed), Play(break_edit=moved)):
            before = copy.deepcopy(google.saved)
            with self.assertRaises(ValueError):
                self.run_release(google)
            self.assertEqual(google.saved, before)
            self.assertEqual(google.calls[-1], "DELETE ")

    def test_waits_for_both_releases_and_the_purchase(self):
        def state(live, testing):
            return lambda track: {"result": "ok", "releases": [
                {"state": live if track == "production" else testing, "codes": ["7" if track == "production" else "8"]}]}
        for live, testing, sale in (("IN_REVIEW", "PUBLISHED", "ACTIVE"), ("PUBLISHED", "IN_REVIEW", "ACTIVE"),
                                    ("PUBLISHED", "PUBLISHED", "DRAFT"), ("PUBLISHED", "PUBLISHED", "ACTIVE")):
            with patch.object(prod.play, "lifecycle", side_effect=state(live, testing)), patch("builtins.print"), \
                    patch.object(prod.play, "read_product", return_value={"x": 1}), \
                    patch.object(prod.play, "check_product", return_value=(sale, 1)):
                if (live, testing, sale) == ("PUBLISHED", "PUBLISHED", "ACTIVE"):
                    prod.ready()
                else:
                    with self.assertRaises(ValueError):
                        prod.ready()

    def test_store_text(self):
        self.assertLessEqual(len(prod.DESCRIPTION), 4000)
        self.assertNotIn("iCloud", prod.DESCRIPTION)


class DataSafety(unittest.TestCase):
    def test_answers(self):
        rows = {(r[prod.form.Q], r[prod.form.R]): r[prod.form.V]
                for r in csv.DictReader(io.StringIO(prod.safety_form())) if r[prod.form.V]}
        types = {r for (q, r), v in rows.items() if q.startswith("PSL_DATA_TYPES_") and v == "TRUE"}
        self.assertEqual(types, set(prod.ANSWERS))
        self.assertFalse([k for k in rows if "ADVERTISING" in k[1] or "LOCATION" in k[0]])
        self.assertEqual(rows[("PSL_SUPPORT_DATA_DELETION_BY_USER", "DATA_DELETION_YES")], "TRUE")
        self.assertNotIn(("PSL_SUPPORT_DATA_DELETION_BY_USER", "DATA_DELETION_NO"), rows)
        self.assertEqual(rows[("PSL_DATA_DELETION_URL", "")], prod.PRIVACY)


if __name__ == "__main__":
    unittest.main()
