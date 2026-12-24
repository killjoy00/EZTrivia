"""One-time Play production release of the reviewed Pop Legends code 7."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import zipfile

import poplegends_android as packaging
from pop_recover import inventory, open_edit, upload
from portfolio_play_status import collect, reader

PKG = "com.rsm.poplegends"
SOURCE = "9a1a5a1922b3a06928c543c6a6a24f3a21962f87"
TREE = "ef1d98e6a811fa3d50129c09370d378d9185deb2"
EXPECTED = {
    **packaging.EXPECTED,
    "source_sha": SOURCE, "reviewed_tree": TREE,
    "version_name": "0.29.0", "version_code": 7,
    "target": "production", "track": "production", "ads_removed": True,
    "release_notes": ("Choices are simpler. Upgrades, routes and shops now ask one question, with a few short answers. "
                      "Tap More info for the full rules. Your heroes stay in place on the Heroes screen, "
                      "Forge items line up, and the launcher no longer covers the aim label.")
}
RELEASE_NAME = "Pop Legends 0.29.0 (7)"
SIGNED = Path("signed-candidate/pop-legends-0.29.0.aab")
OUT = Path("poplegends-code7-play-receipt.json")
API = packaging.play_api
require = packaging.require
CHECK_COMMERCE = packaging.verify_offline_commerce


def verify_offline_commerce(commerce, *, ads_removed=False):
    # The game source is now formatted with spaces around "=". Compare the same
    # declaration without them, and keep every other shared check.
    CHECK_COMMERCE(re.sub(rb"[ \t]*=[ \t]*", b"=", commerce), ads_removed=ads_removed)


def configure():
    # Bind the existing compile/package verifier to these exact constants only
    # in this process. Prior authorized code 3 workflows remain unchanged.
    packaging.request = lambda: EXPECTED.copy()
    packaging.verify_offline_commerce = verify_offline_commerce


def verify(aab, manifest):
    packaging.verify(aab, manifest)
    with zipfile.ZipFile(aab) as z:
        html = z.read("base/assets/public/index.html")
        require(html.count(b'<meta name="pop-first-expedition" content="grove">') == 1 and
                z.read("base/assets/public/first-expedition.mjs"), "Missing Grove default or opening rules")
        data = z.read("base/assets/public/app.mjs")
        require(all(s in data for s in (b"camp-other-modes", b"Daily Challenge", b"Popocalypse")) and
                b"Cut mixed-color pockets. Plan for the next rows." not in data and
                "base/assets/public/art/actors/pip.webp" in z.namelist(),
                "Compiled assets do not contain the reviewed PR #29 changes")
        names = set(z.namelist())
        atlas = "base/assets/public/art/guardian-atlases/%s.webp"
        require(all(atlas % i in names for i in ("kraken", "toad")) and
                not any(atlas % i in names for i in ("slime", "forge")),
                "Compiled assets do not contain the current Guardians")
        require(b"askChoice" in data and b'let aimLabel = ""' in data,
                "Compiled assets do not contain the simpler choices or the aim label fix")


def artifact():
    data = SIGNED.read_bytes()
    receipt = json.loads(SIGNED.with_name("build-receipt.json").read_text())
    digest = hashlib.sha256(data).hexdigest()
    require(all(receipt.get(k) == v for k, v in EXPECTED.items()) and
            receipt.get("sha256") == digest and receipt.get("bytes") == len(data) and
            receipt.get("signature_verified") is True, "Signed code 7 receipt mismatch")
    return data, digest


def snapshot(snapshot_result, prior, expected_codes, digest=None):
    bundles, tracks, apks = snapshot_result
    binaries = bundles.get("bundles", [])
    require(sorted(str(b["versionCode"]) for b in binaries) == expected_codes and not apks.get("apks"),
            "Unexpected uploaded binary inventory")
    if digest is not None:
        require(any(str(b["versionCode"]) == "7" and b.get("sha256") == digest for b in binaries),
                "Exact signed code 7 not present in Play")
    by_track = {t["track"]: t.get("releases", []) for t in tracks["tracks"]}
    require(len(by_track) == len(tracks["tracks"]), "Duplicate track names")
    rows = [(t, r.get("status"), r.get("versionCodes")) for t, releases in by_track.items() for r in releases]
    require(sorted(rows) == [("internal", "draft", ["3"]), ("production", "completed", [prior])],
            "Unexpected release state; refusing to overwrite")
    return {key: val for key, val in by_track.items() if key != "production"}


def lifecycle():
    return collect(PKG, "production", reader(os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]))


def persist(result):
    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


def promote(data, digest):
    before = lifecycle()
    result = {"package": PKG, "code": 7, "source": SOURCE, "tree": TREE, "sha256": digest,
              "before": before, "commit_attempted": False, "committed": False, "verified_edit": False}
    persist(result)
    require(before == {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["6"]}]},
            "Expected only production code 6 published before update. Read back; do not retry blindly.")
    path = open_edit()
    attempting_commit = False
    try:
        untouched = snapshot(inventory(path), "6", ["1", "2", "3", "6"])
        uploaded = upload(path, data)
        require(str(uploaded.get("versionCode")) == "7" and uploaded.get("sha256") == digest,
                "Unexpected signed upload receipt")
        release = {"name": RELEASE_NAME, "versionCodes": ["7"], "status": "completed",
                   "releaseNotes": [{"language": "en-US", "text": EXPECTED["release_notes"]}]}
        API("PUT", path + "/tracks/production", json.dumps({"track": "production", "releases": [release]}).encode())
        require(snapshot(inventory(path), "7", ["1", "2", "3", "6", "7"], digest) == untouched,
                "A non-production track changed before commit")
        API("POST", path + ":validate", b"")
        result["validated"] = True
        persist(result)
        attempting_commit = True
        result["commit_attempted"] = True
        persist(result)
        API("POST", path + ":commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW", b"")
        result["committed"] = True
        persist(result)
    finally:
        if not attempting_commit:
            API("DELETE", path)
    check = open_edit()
    try:
        require(snapshot(inventory(check), "7", ["1", "2", "3", "6", "7"], digest) == untouched,
                "Non-production tracks changed after commit")
        result["verified_edit"] = True
        persist(result)
    finally:
        API("DELETE", check)
    result["after"] = lifecycle()
    persist(result)
    # An accepted edit isn't proof that Google has published it. The scheduled
    # release audit can check the lifecycle again without making another edit.


if __name__ == "__main__":
    configure()
    operation, *args = sys.argv[1:]
    if operation == "promote":
        require(not args, "Unexpected promotion arguments")
        promote(*artifact())
    elif operation == "audit":
        require(not args, "Unexpected audit arguments")
        persist({"package": PKG, "code": 7, "production_lifecycle": lifecycle(), "read_only": True})
    else:
        {"approve": packaging.approve, "prepare": packaging.prepare,
         "verify": verify, "receipt": packaging.receipt}[operation](*args)
