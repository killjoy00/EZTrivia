import copy
import csv
import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import eztrivia_play_listing as listing

ROOT = Path(__file__).resolve().parent.parent
REQUEST = json.loads((ROOT / ".github/eztrivia-play-listing.json").read_text())


class FakePlay:
    """Just enough of Google Play: edits start from the live copy, and only a commit changes it."""

    def __init__(self):
        self.live = {"listing": {"language": "en-US", "title": "Old", "video": "kept"}, "images": {}}
        self.edits, self.log = {}, []

    def request(self, method, url, timeout=None, params=None, json=None, data=None, headers=None):
        path = url.split("/edits")[-1].strip("/")
        self.log.append(f"{method} {path}")
        reply = lambda body: SimpleNamespace(ok=True, status_code=200, content=b"x", text="", json=lambda: body)
        if path == "":
            edit = str(len(self.edits) + 1)
            self.edits[edit] = copy.deepcopy(self.live)
            return reply({"id": edit})
        name, _, action = path.partition(":")
        state = self.edits[name.split("/")[0]]
        parts = name.split("/")
        if action:
            if action == "commit":
                assert params == {"changesInReviewBehavior": "ERROR_IF_IN_REVIEW"}
                self.live = state
            return reply({})
        if parts[1] == "tracks":
            return reply({"releases": [{"status": "completed", "versionCodes": ["14"]}]})
        if len(parts) == 3:
            if method == "PUT":
                state["listing"] = json
            return reply(state["listing"])
        kind = parts[3]
        if method == "DELETE":
            state["images"][kind] = []
        elif method == "POST":
            state["images"][kind].append({"sha256": hashlib.sha256(data).hexdigest()})
        return reply({"images": state["images"].get(kind, [])})

    def delete(self, url, timeout=None):
        self.edits.pop(url.rsplit("/", 1)[-1])


def png(path, size, mark):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", *size) + mark.encode())


class ListingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in listing.SCREENS:
            png(self.root / "android-phone" / name, (1080, 1920), name)
        png(self.root / "feature-graphic.png", (1024, 500), "graphic")

    def request(self, mode):
        return {**REQUEST, "mode": mode, "screenshotRun": "1", "ownerApproved": mode == "publish"}

    def test_the_request_is_the_approved_text(self):
        listing.check_request(REQUEST)
        self.assertEqual(REQUEST["title"], "EZ Trivia: Daily Quiz Game")
        self.assertEqual(REQUEST["shortDescription"],
                         "Ten new questions every day, the same for everyone. Challenge your friends.")

    def test_the_counts_come_from_the_question_bank(self):
        with (ROOT / "QuestionReview.csv").open(encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        counts = f"{len(rows):,} questions across {len({r['category'] for r in rows})} categories"
        self.assertIn(counts, REQUEST["fullDescription"])
        self.assertNotIn("2,341", REQUEST["fullDescription"])
        self.assertNotIn("16 categories", REQUEST["fullDescription"])

    def test_the_notes_and_the_basics_sync_expect_the_same_text(self):
        notes = (ROOT / "android/PLAY_STORE.md").read_text()
        basics = (ROOT / "Scripts/sync_play_store_basics.py").read_text()
        self.assertIn(REQUEST["fullDescription"], notes)
        for key in ("title", "shortDescription"):
            self.assertIn(REQUEST[key], notes)
            self.assertIn(f'= "{REQUEST[key]}"', basics)

    def test_publishing_needs_approval_and_images(self):
        with self.assertRaises(SystemExit):
            listing.check_request({**self.request("publish"), "ownerApproved": False})
        with self.assertRaises(SystemExit):
            listing.check_request({**self.request("rehearse"), "screenshotRun": ""})
        (self.root / "android-phone" / listing.SCREENS[2]).unlink()
        with self.assertRaises(SystemExit):
            listing.images(self.root)

    def test_inspect_and_rehearse_leave_the_listing_alone(self):
        for mode in ("inspect", "rehearse"):
            play = FakePlay()
            before = copy.deepcopy(play.live)
            listing.run(listing.Play(play), self.request(mode), listing.images(self.root))
            self.assertEqual(play.live, before)
            self.assertEqual(play.edits, {})
            self.assertFalse(any("commit" in line for line in play.log))

    def test_publish_saves_text_and_images_in_order(self):
        play, files = FakePlay(), listing.images(self.root)
        listing.run(listing.Play(play), self.request("publish"), files)
        self.assertEqual(play.live["listing"]["title"], REQUEST["title"])
        self.assertEqual(play.live["listing"]["video"], "kept")
        self.assertEqual([i["sha256"] for i in play.live["images"]["phoneScreenshots"]],
                         [hashlib.sha256(f.read_bytes()).hexdigest() for f in files["phoneScreenshots"]])
        self.assertEqual(len(play.live["images"]["featureGraphic"]), 1)


if __name__ == "__main__":
    unittest.main()
