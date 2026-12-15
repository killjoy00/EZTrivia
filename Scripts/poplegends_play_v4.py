"""One-time Play production release of the reviewed Pop Legends code 4."""
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile

import poplegends_android as packaging
from pop_recover import inventory, open_edit, upload
from portfolio_play_status import collect, reader

PKG = "com.rsm.poplegends"
SOURCE = "b9178d08e957323c3edc502374645e4182aded59"
TREE = "faec2fcc7ec96b1a1b05bd794b801655ed2646c1"
EXPECTED = {
    **packaging.EXPECTED,
    "source_sha": SOURCE, "reviewed_tree": TREE,
    "version_name": "0.27.1", "version_code": 4,
    "target": "production", "track": "production",
    "release_notes": ("A redesigned Bloomwood opening with new powers and improved shooting. "
                      "Find Daily Challenge and Popocalypse on Camp, with updated hero previews and clearer instructions.")
}
RELEASE_NAME = "Pop Legends 0.27.1 (4)"
SIGNED = Path("signed-candidate/pop-legends-0.27.1.aab")
OUT = Path("poplegends-code4-play-receipt.json")
API = packaging.play_api
require = packaging.require


def configure():
    # Bind the existing compile/package verifier to these exact constants only
    # in this process. Prior authorized code 3 workflows remain unchanged.
    packaging.request = lambda: EXPECTED.copy()


def verify(aab, manifest):
    packaging.verify(aab, manifest)
    with zipfile.ZipFile(aab) as z:
        data = z.read("base/assets/public/app.mjs")
        require(all(s in data for s in (b"camp-other-modes", b"Daily Challenge", b"Popocalypse")) and
                b"Cut mixed-color pockets. Plan for the next rows." not in data and
                "base/assets/public/art/actors/pip.webp" in z.namelist(),
                "Compiled assets do not contain the reviewed PR #29 changes")


def artifact():
    data = SIGNED.read_bytes()
    receipt = json.loads(SIGNED.with_name("build-receipt.json").read_text())
    digest = hashlib.sha256(data).hexdigest()
    require(all(receipt.get(k) == v for k, v in EXPECTED.items()) and
            receipt.get("sha256") == digest and receipt.get("bytes") == len(data) and
            receipt.get("signature_verified") is True, "Signed code 4 receipt mismatch")
    return data, digest


def snapshot(snapshot_result, prior, expected_codes, digest=None):
    bundles, tracks, apks = snapshot_result
    binaries = bundles.get("bundles", [])
    require(sorted(str(b["versionCode"]) for b in binaries) == expected_codes and not apks.get("apks"),
            "Unexpected uploaded binary inventory")
    if digest is not None:
        require(any(str(b["versionCode"]) == "4" and b.get("sha256") == digest for b in binaries),
                "Exact signed code 4 not present in Play")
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
    result = {"package": PKG, "code": 4, "source": SOURCE, "tree": TREE, "sha256": digest,
              "before": before, "commit_attempted": False, "committed": False, "verified_edit": False}
    persist(result)
    require(before == {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["2"]}]},
            "Expected only production code 2 published before update. Read back; do not retry blindly.")
    path = open_edit()
    attempting_commit = False
    try:
        untouched = snapshot(inventory(path), "2", ["1", "2", "3"])
        uploaded = upload(path, data)
        require(str(uploaded.get("versionCode")) == "4" and uploaded.get("sha256") == digest,
                "Unexpected signed upload receipt")
        release = {"name": RELEASE_NAME, "versionCodes": ["4"], "status": "completed",
                   "releaseNotes": [{"language": "en-US", "text": EXPECTED["release_notes"]}]}
        API("PUT", path + "/tracks/production", json.dumps({"track": "production", "releases": [release]}).encode())
        require(snapshot(inventory(path), "4", ["1", "2", "3", "4"], digest) == untouched,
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
        require(snapshot(inventory(check), "4", ["1", "2", "3", "4"], digest) == untouched,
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
        persist({"package": PKG, "code": 4, "production_lifecycle": lifecycle(), "read_only": True})
    else:
        {"approve": packaging.approve, "prepare": packaging.prepare,
         "verify": verify, "receipt": packaging.receipt}[operation](*args)
