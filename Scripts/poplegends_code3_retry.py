"""One-time recovery of the already signed Pop Legends code 3 internal draft.

The authenticated December 15 inventory includes production code 2. Do not
touch that track, and reject any other inventory or production change.
"""
import hashlib
import json
import sys

from pop_recover import candidate, inventory, open_edit, upload, verify
from poplegends_android import EXPECTED, play_api, require

PRODUCTION = ("production", "completed", ["2"])
TARGET = str(EXPECTED["version_code"])


def snapshot(bundles, tracks, apks, code, expected_codes):
    require(TARGET == "3", "Unexpected recovery target")
    require(sorted(str(b["versionCode"]) for b in bundles.get("bundles", []))
            == expected_codes and not apks.get("apks"), "Unexpected binary inventory")
    rows = sorted((t["track"], r["status"], r.get("versionCodes"))
                  for t in tracks["tracks"] for r in t.get("releases", []))
    require(rows == sorted([PRODUCTION, ("internal", "draft", [code])]),
            "Expected unchanged production code 2 and exact internal draft")
    production = [t for t in tracks["tracks"] if t["track"] == "production"]
    require(len(production) == 1, "Ambiguous production track")
    return production[0]


def confirm(prefix, digest, production):
    bundles, tracks, apks = inventory(prefix)
    require(snapshot(bundles, tracks, apks, TARGET, ["1", "2", TARGET]) == production,
            "Production track changed")
    found = [b for b in bundles["bundles"] if str(b["versionCode"]) == TARGET]
    require(len(found) == 1, "Missing exact target bundle")
    verify(found[0], digest)


def recover(data):
    digest = hashlib.sha256(data).hexdigest()
    prefix = open_edit()
    committing = False
    try:
        production = snapshot(*inventory(prefix), "2", ["1", "2"])
        verify(upload(prefix, data), digest)
        release = {"status": "draft", "versionCodes": [TARGET],
                   "name": "Pop Legends 0.27.0 (v3)",
                   "releaseNotes": [{"language": "en-US", "text": EXPECTED["release_notes"]}]}
        play_api("PUT", prefix + "/tracks/internal",
                 json.dumps({"track": "internal", "releases": [release]}).encode())
        # Verify production is byte-for-byte equivalent as parsed JSON and
        # the exact target is draft-only before committing the edit.
        confirm(prefix, digest, production)
        committing = True
        play_api("POST", prefix + ":commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW", b"")
    finally:
        if not committing:
            play_api("DELETE", prefix)
    prefix = open_edit()
    try:
        confirm(prefix, digest, production)
        print("Verified signed code 3 on internal as draft; production code 2 unchanged.")
    finally:
        play_api("DELETE", prefix)


if __name__ == "__main__":
    data = candidate()
    if sys.argv[1:] == ["--recover"]:
        recover(data)
    elif not sys.argv[1:]:
        print("Exact signed recovery artifact receipt verified; no Play write.")
    else:
        raise SystemExit("Unexpected recovery arguments")
