#!/usr/bin/env python3
"""EZ Trivia's Google Play listing: look at it, rehearse a change, then publish it.

.github/eztrivia-play-listing.json names one mode:
  inspect   prints the live text, images and production build; changes nothing.
  rehearse  saves the text and images in a draft edit, lets Play validate it, then throws it away.
  publish   does the same and commits it, then reads the live listing back.

Contact details and the store icon belong to sync_play_store_basics.py.
"""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

PACKAGE, LANGUAGE = "com.rsm.eztrivia", "en-US"
REQUEST = Path(".github/eztrivia-play-listing.json")
BASE = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PACKAGE}/edits"
UPLOAD = f"https://androidpublisher.googleapis.com/upload/androidpublisher/v3/applications/{PACKAGE}/edits"
LIMITS = {"title": 30, "shortDescription": 80, "fullDescription": 4000}
SCREENS = ["01-friend.png", "02-daily.png", "03-answered.png", "04-daily-result.png", "05-categories.png",
           "06-achievements.png"]


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def check_request(request):
    require(request["package"] == PACKAGE and request["language"] == LANGUAGE, "Wrong app")
    require(request["mode"] in ("inspect", "rehearse", "publish"), "Unknown mode")
    for key, limit in LIMITS.items():
        require(0 < len(request[key]) <= limit and request[key] == request[key].strip(), "Text length: " + key)
    if request["mode"] != "inspect":
        require(request["screenshotRun"].isdigit(), "Name the screenshot run")
    if request["mode"] == "publish":
        require(request["ownerApproved"] is True, "The owner has not approved this")
    return request


def images(root):
    """Image type to files, checked before anything is sent."""
    phone = [root / "android-phone" / name for name in SCREENS]
    found = {"phoneScreenshots": phone, "featureGraphic": [root / "feature-graphic.png"]}
    for kind, files in found.items():
        for file in files:
            require(file.is_file(), f"Missing {file.name}")
            header = file.read_bytes()[:24]
            require(header[:8] == b"\x89PNG\r\n\x1a\n", f"{file.name} is not a PNG")
            size = struct.unpack(">II", header[16:24])
            require(size == ((1024, 500) if kind == "featureGraphic" else (1080, 1920)), f"{file.name} is {size}")
    require(sorted(p.name for p in (root / "android-phone").iterdir()) == SCREENS, "Unexpected screenshots")
    return found


class Play:
    def __init__(self, session):
        self.session = session

    def call(self, method, url, **options):
        response = self.session.request(method, url, timeout=120, **options)
        require(response.ok, f"{method} {url.split('/edits')[-1]}: HTTP {response.status_code}: {response.text[:2000]}")
        return response.json() if response.content else {}

    def listing(self, edit):
        return self.call("GET", f"{BASE}/{edit}/listings/{LANGUAGE}")

    def hashes(self, edit, kind):
        rows = self.call("GET", f"{BASE}/{edit}/listings/{LANGUAGE}/{kind}").get("images", [])
        return [row["sha256"] for row in rows]


def inspect(play, edit, request):
    live = play.listing(edit)
    for key in LIMITS:
        print(f"LIVE {key}:\n{live.get(key)}\n")
    print("Video:", live.get("video") or "none")
    for kind in ("phoneScreenshots", "sevenInchScreenshots", "tenInchScreenshots", "featureGraphic", "icon"):
        print(kind, len(play.hashes(edit, kind)))
    for release in play.call("GET", f"{BASE}/{edit}/tracks/production").get("releases", []):
        print("Production:", release.get("status"), release.get("name"), release.get("versionCodes"))
    print("Text already matches the request:", all(live.get(k) == request[k] for k in LIMITS))
    print("INSPECT ONLY; nothing was changed.")


def apply(play, edit, request, files):
    listing = play.listing(edit)
    listing.update({key: request[key] for key in LIMITS})
    play.call("PUT", f"{BASE}/{edit}/listings/{LANGUAGE}", json=listing)
    for kind, paths in files.items():
        play.call("DELETE", f"{BASE}/{edit}/listings/{LANGUAGE}/{kind}")
        for path in paths:
            play.call("POST", f"{UPLOAD}/{edit}/listings/{LANGUAGE}/{kind}", params={"uploadType": "media"},
                      headers={"Content-Type": "image/png"}, data=path.read_bytes())
    verify(play, edit, request, files)
    play.call("POST", f"{BASE}/{edit}:validate", json={})


def verify(play, edit, request, files):
    saved = play.listing(edit)
    for key in LIMITS:
        require(saved.get(key) == request[key], f"Play did not save {key}")
    for kind, paths in files.items():
        sent = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
        require(play.hashes(edit, kind) == sent, f"Play's {kind} are not the ones sent, in order")


def run(play, request, files):
    edit = play.call("POST", BASE, json={})["id"]
    committed = False
    try:
        if request["mode"] == "inspect":
            return inspect(play, edit, request)
        apply(play, edit, request, files)
        if request["mode"] == "rehearse":
            print("REHEARSED: Play accepts the text and images. The draft was thrown away; the live listing is unchanged.")
            return
        # Refuse rather than pull a release or listing that Google is already reviewing.
        play.call("POST", f"{BASE}/{edit}:commit", json={},
                  params={"changesInReviewBehavior": "ERROR_IF_IN_REVIEW"})
        committed = True
    finally:
        if not committed:
            play.session.delete(f"{BASE}/{edit}", timeout=60)
    check = play.call("POST", BASE, json={})["id"]
    try:
        verify(play, check, request, files)
    finally:
        play.session.delete(f"{BASE}/{check}", timeout=60)
    print("COMMITTED and read back from Google Play. Google may still review it before players see it.")


def main():
    request = check_request(json.loads(REQUEST.read_text()))
    if "--check" in sys.argv:
        return
    files = {} if request["mode"] == "inspect" else images(Path(os.environ["LISTING_IMAGES"]))
    import requests
    session = requests.Session()
    session.headers["Authorization"] = "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]
    run(Play(session), request, files)


if __name__ == "__main__":
    main()
