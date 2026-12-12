"""Recover only the archived first Pop Legends Android draft."""
import hashlib
import json
import pathlib
import re
import urllib.request
import urllib.error
import os

from poplegends_android import EXPECTED, PKG, play_api, require, require_empty_history

ROOT = pathlib.Path("signed-candidate")
ARCHIVE = 16636036678


def candidate():
    request = json.loads(pathlib.Path(".github/poplegends-android-request.json").read_text())
    require(request == dict(EXPECTED, recover_artifact=ARCHIVE), "Unexpected recovery request")
    receipt = json.loads((ROOT / "build-receipt.json").read_text())
    data = (ROOT / "pop-legends-0.27.0.aab").read_bytes()
    require(all(receipt.get(k) == v for k, v in EXPECTED.items())
            and receipt.get("signature_verified") is True and receipt.get("bytes") == len(data)
            and receipt.get("sha256") == hashlib.sha256(data).hexdigest(), "Archive mismatch")
    return data


def upload(prefix, data):
    url = "https://androidpublisher.googleapis.com/upload/androidpublisher/v3/applications/" + PKG
    req = urllib.request.Request(url + prefix + "/bundles?uploadType=media", data=data,
        headers={"Authorization": "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"],
                 "Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"Bundle upload failed (HTTP {err.code})") from None


def inventory(prefix):
    bundles = play_api("GET", prefix + "/bundles")
    tracks = play_api("GET", prefix + "/tracks")
    apks = play_api("GET", prefix + "/apks")
    require(isinstance(tracks.get("tracks"), list) and
            {"internal", "production"} <= {t["track"] for t in tracks["tracks"]}, "Missing tracks")
    print("Bundles:", [b["versionCode"] for b in bundles.get("bundles", [])],
          "APKs:", len(apks.get("apks", [])), "Releases:",
          [(t["track"], r["status"], r.get("versionCodes")) for t in tracks["tracks"]
           for r in t.get("releases", [])])
    return bundles, tracks, apks


def open_edit():
    edit = play_api("POST", "/edits", b"{}").get("id")
    require(isinstance(edit, str) and re.fullmatch(r"[A-Za-z0-9_-]+", edit), "Invalid edit")
    return "/edits/" + edit


def verify(bundle, digest):
    require(str(bundle.get("versionCode")) == "1" and bundle.get("sha256") == digest,
            "Unexpected Play bundle identity")


def recover(data):
    digest = hashlib.sha256(data).hexdigest()
    prefix = open_edit()
    committing = False
    try:
        require_empty_history(*inventory(prefix))
        listings = play_api("GET", prefix + "/listings")
        print("Listing locales:", [i["language"] for i in listings.get("listings", [])])
        verify(upload(prefix, data), digest)
        release = {"status": "draft", "versionCodes": ["1"], "name": "Pop Legends 0.27.0 (v1)",
                   "releaseNotes": [{"language": "en-US", "text": EXPECTED["release_notes"]}]}
        play_api("PUT", prefix + "/tracks/internal",
                 json.dumps({"track": "internal", "releases": [release]}).encode())
        committing = True
        play_api("POST", prefix + ":commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW", b"")
    finally:
        if not committing:
            play_api("DELETE", prefix)
    prefix = open_edit()
    try:
        bundles, tracks, apks = inventory(prefix)
        require(len(bundles["bundles"]) == 1 and not apks.get("apks"), "Unexpected binaries")
        verify(bundles["bundles"][0], digest)
        require([(t["track"], r["status"], r.get("versionCodes")) for t in tracks["tracks"]
                 for r in t.get("releases", [])] == [("internal", "draft", ["1"])],
                "Committed draft not verified")
        print("Confirmed exact signed code 1 on internal as draft only.")
    finally:
        play_api("DELETE", prefix)


if __name__ == "__main__":
    import sys
    data = candidate()
    if sys.argv[1:] == ["--recover"]:
        recover(data)
