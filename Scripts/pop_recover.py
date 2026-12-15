"""Replace only the verified existing internal code 2 draft with signed code 3."""
import hashlib
import json
import pathlib
import re
import urllib.request
import urllib.error
import os

from poplegends_android import EXPECTED, PKG, play_api, require, request

ROOT = pathlib.Path("signed-candidate")
PRIOR_CODES = ["1", "2"]
PRIOR_DRAFT = [("internal", "draft", ["2"])]
TARGET_CODE = str(EXPECTED["version_code"])



def candidate():
    request()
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
    require(str(bundle.get("versionCode")) == TARGET_CODE and bundle.get("sha256") == digest,
            "Unexpected Play bundle identity")


def releases(tracks):
    return [(t["track"], r["status"], r.get("versionCodes")) for t in tracks["tracks"]
            for r in t.get("releases", [])]


def recover(data):
    digest = hashlib.sha256(data).hexdigest()
    prefix = open_edit()
    committing = False
    try:
        bundles, tracks, apks = inventory(prefix)
        require(sorted(str(b.get("versionCode")) for b in bundles.get("bundles", [])) == PRIOR_CODES
                and not apks.get("apks") and releases(tracks) == PRIOR_DRAFT,
                "Expected historical bundles 1 and 2, only internal draft 2, and no APKs")
        listings = play_api("GET", prefix + "/listings")
        for item in listings.get("listings", []):
            if item.get("language") == "en-US":
                print("Listing fields present:", [key for key in ("title", "shortDescription", "fullDescription") if item.get(key)])
                for kind in ("icon", "featureGraphic", "phoneScreenshots"):
                    images = play_api("GET", prefix + "/listings/en-US/" + kind)
                    print(kind, len(images.get("images", [])))
        verify(upload(prefix, data), digest)
        release = {"status": "draft", "versionCodes": [TARGET_CODE], "name": "Pop Legends 0.27.0 (v3)",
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
        found = [b for b in bundles["bundles"] if str(b.get("versionCode")) == TARGET_CODE]
        require(len(found) == 1 and not apks.get("apks")
                and sorted(str(b.get("versionCode")) for b in bundles["bundles"]) == PRIOR_CODES + [TARGET_CODE],
                "Unexpected binaries")
        verify(found[0], digest)
        require(releases(tracks) == [("internal", "draft", [TARGET_CODE])], "Draft 3 unverified")
        print("Confirmed exact signed code 3 on internal as draft only.")
    finally:
        play_api("DELETE", prefix)


if __name__ == "__main__":
    import sys
    data = candidate()
    if sys.argv[1:] == ["--recover"]:
        recover(data)
