"""One-time internal-only release of the already signed Pop Legends code 4."""
import hashlib
import json
import os
from pathlib import Path
import sys

import poplegends_play_v4 as original
from poplegends_android import play_api as api, require
from pop_recover import inventory, open_edit, upload
from portfolio_play_status import collect, reader

PKG = "com.rsm.poplegends"
DIGEST = "12ef83e84d5b02cd3fb5baeaf702620fef38302bd77ff7582aa0d38ba6a229f6"
OUT = Path("poplegends-code4-internal-receipt.json")
PUBLISHED_2 = {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["2"]}]}
PUBLISHED_4 = {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": ["4"]}]}
RELEASE = {
    "name": "Pop Legends 0.27.1 (4) internal test",
    "status": "completed",
    "versionCodes": ["4"],
    "releaseNotes": [{"language": "en-US", "text": original.EXPECTED["release_notes"]}],
}


def candidate():
    data, digest = original.artifact()
    require(digest == DIGEST and original.PKG == PKG, "Unapproved signed candidate")
    return data


def lookup(track):
    return collect(PKG, track, reader(os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]))


def snapshot(content, after):
    bundles, tracks, apks = content
    require(isinstance(tracks.get("tracks"), list), "Missing track inventory")
    by_track = {t["track"]: t for t in tracks["tracks"]}
    require(len(by_track) == len(tracks["tracks"]) and
            {"production", "internal"} <= by_track.keys(), "Missing or duplicate tracks")
    rows = sorted((t["track"], r.get("status"), r.get("versionCodes"))
                  for t in by_track.values() for r in t.get("releases", []))
    require(rows == [("internal", "completed" if after else "draft", ["4" if after else "3"]),
                     ("production", "completed", ["2"])], "Unexpected track inventory")
    if after:
        actual = by_track["internal"]["releases"][0]
        require(all(actual.get(k) == v for k, v in RELEASE.items()),
                "Unexpected internal release details")
    binaries = {str(b["versionCode"]): b for b in bundles.get("bundles", [])}
    require(len(binaries) == len(bundles.get("bundles", [])) and not apks.get("apks") and
            sorted(binaries) == (["1", "2", "3", "4"] if after else ["1", "2", "3"]),
            "Unexpected binary inventory")
    if after:
        require(binaries["4"].get("sha256") == DIGEST, "Unapproved Play bundle")
    return ({name: track for name, track in by_track.items() if name != "internal"},
            {code: value for code, value in binaries.items() if code != "4"}, apks)


def persist(receipt):
    OUT.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, sort_keys=True), flush=True)


def verify_committed(receipt, baseline):
    path = open_edit()
    try:
        require(snapshot(inventory(path), after=True) == baseline, "Non-internal inventory differs")
    finally:
        api("DELETE", path)
    receipt["internal_assignment_verified"] = True
    receipt["production_after"] = lookup("production")
    receipt["internal_lifecycle"] = lookup("internal")
    persist(receipt)
    require(receipt["production_after"] == PUBLISHED_2 and receipt["internal_lifecycle"] == PUBLISHED_4,
            "Tester availability not confirmed; use read-only lifecycle checks, never rerun this release")


def release(data, publishing_overview_verified):
    require(publishing_overview_verified, "No verified clean Play Publishing overview")
    require(hashlib.sha256(data).hexdigest() == DIGEST, "Wrong signed artifact")
    receipt = {"package": PKG, "target_track": "internal", "code": 4, "sha256": DIGEST,
               "production_before": lookup("production"), "internal_before": lookup("internal"),
               "commit_attempted": False, "committed": False}
    persist(receipt)
    require(receipt["production_before"] == PUBLISHED_2,
            "Production code 2 not confirmed published; do not disturb outstanding review")
    # The summaries endpoint labels these artifacts active; a draft may omit
    # them. The independent edit snapshot below must still prove exact draft 3.
    require(receipt["internal_before"] in (
        {"result": "ok", "releases": [{"state": "DRAFT", "codes": ["3"]}]},
        {"result": "ok", "releases": [{"state": "DRAFT", "codes": []}]},
    ), "Expected only an internal draft; do not rerun after an uncertain edit")
    path = open_edit()
    try:
        baseline = snapshot(inventory(path), after=False)
        result = upload(path, data)
        require(str(result.get("versionCode")) == "4" and result.get("sha256") == DIGEST,
                "Play upload receipt mismatch")
        api("PUT", path + "/tracks/internal", json.dumps({"track": "internal", "releases": [RELEASE]}).encode())
        require(snapshot(inventory(path), after=True) == baseline, "Non-internal inventory changed")
        api("POST", path + ":validate", b"")
        require(lookup("production") == PUBLISHED_2, "Production lifecycle changed before commit")
        receipt["commit_attempted"] = True
        persist(receipt)
        # Do not send any pending Console changes for review. Explicitly fail if
        # review starts before commit. Never retry an uncertain commit.
        api("POST", path + ":commit?changesNotSentForReview=true&changesInReviewBehavior=ERROR_IF_IN_REVIEW", b"")
        receipt["committed"] = True
        persist(receipt)
    finally:
        if not receipt["commit_attempted"]:
            api("DELETE", path)
    verify_committed(receipt, baseline)


def audit():
    receipt = {"package": PKG, "read_only": True,
               "production_lifecycle": lookup("production"), "internal_lifecycle": lookup("internal")}
    persist(receipt)
    require(all(receipt[key]["result"] == "ok" for key in ("production_lifecycle", "internal_lifecycle")),
            "A Play lifecycle endpoint is unavailable; no store changes were attempted")


if __name__ == "__main__":
    args = sys.argv[1:]
    require(args in ([], ["--release"], ["--audit"]), "Unexpected arguments")
    if args == ["--audit"]:
        audit()
    elif args == ["--release"]:
        release(candidate(), os.getenv("CLEAN_PLAY_PUBLISHING_OVERVIEW") == "true")
    else:
        candidate()
        print("Exact signed code 4 artifact verified; no Play writes.")
