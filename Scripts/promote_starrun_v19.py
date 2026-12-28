#!/usr/bin/env python3
"""One-time owner-authorized Star/Run build 19 production release.

No upload, no other package, no policy form edits. Match the accepted bundle to
the signed workflow artifact byte for byte; validate before commit. A fresh
lifecycle read, not the edit commit alone, is the evidence of publication.
"""
import argparse
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

PACKAGE = "com.rsm.starrun"
BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/" + PACKAGE
VERSION = 19
PREVIOUS = 18
NAME = "Star/Run 1.6 (v19)"
SITE = "https://killjoy00.github.io/"
OLD_COPY = "Free to play. No ads in this release."
NEW_COPY = "Free to play. Includes banner ads on select menus and run results."

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def codes(release):
    return sorted(int(code) for code in release.get("versionCodes", []))

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def candidate(bundles, internal, prod, expected_sha, status="completed"):
    bundle = [b for b in bundles if int(b["versionCode"]) == VERSION]
    require(len(bundle) == 1, "Expected exactly one accepted build 19 bundle")
    require(bundle[0].get("sha256", "").lower() == expected_sha, "Signed artifact differs from Play bundle")
    prod_releases = prod.get("releases", [])
    if len(prod_releases) == 1 and codes(prod_releases[0]) == [VERSION]:
        require(prod_releases[0].get("status") == "completed", "Build 19 already exists in a different production release state; no change")
        return None
    require(len(prod_releases) == 1 and codes(prod_releases[0]) == [PREVIOUS] and prod_releases[0].get("status") == "completed",
            "Unexpected current Production release; refusing to overwrite")
    internal_releases = internal.get("releases", [])
    matching = [r for r in internal_releases if codes(r) == [VERSION] and r.get("name") == NAME and r.get("status") == status]
    require(len(matching) == 1, "Expected exact signed internal build 19 in state " + status)
    require(max((c for r in internal_releases for c in codes(r)), default=0) == VERSION,
            "Newer internal release exists")
    require(max((int(b["versionCode"]) for b in bundles), default=0) == VERSION,
            "Newer uploaded bundle exists")
    return matching[0]

def update_copy(listing):
    require(listing.get("title") == "Star/Run", "Wrong or missing listing title")
    old = listing.get("fullDescription", "")
    require(bool(old), "Missing listing description")
    if OLD_COPY in old:
        require(old.count(OLD_COPY) == 1, "Ambiguous ad-free claim")
        return old.replace(OLD_COPY, NEW_COPY)
    # Owner may already have corrected the live listing; do not override it.
    require(not re.search(r"\bad[- ]free\b|\bno ads\b|\bwithout ads\b", old, re.I), "Unrecognized ad-free claim in current listing")
    return None

def api(token, path, method="GET", data=None):
    url = BASE + path
    req = urllib.request.Request(url, method=method,
        headers={"Authorization": "Bearer " + token, "Accept": "application/json",
                 "Content-Type": "application/json"},
        data=json.dumps(data).encode() if data is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        # Keep diagnostics useful, but do not dump raw account or edit details.
        try:
            error = json.loads(e.read()).get("error", {})
            reasons = [x.get("reason", "") for x in error.get("errors", [])]
        except Exception:
            reasons = []
        raise RuntimeError(f"Play {method} HTTP {e.code}; reasons: {', '.join(reasons)}") from None

def lifecycle(token, track="production"):
    require(track in {"internal", "production"}, "Unexpected track")
    result = api(token, f"/tracks/{track}/releases")
    releases = []
    for release in result.get("releases", []):
        if release.get("track") != track:
            continue
        version_codes = sorted(str(a["versionCode"]) for a in release.get("activeArtifacts", []))
        releases.append({"codes": version_codes, "state": release.get("releaseLifecycleState", "UNSPECIFIED")})
    return releases

def self_test():
    sha = "a" * 64
    bundles = [{"versionCode": VERSION, "sha256": sha}]
    draft = {"name": NAME, "versionCodes": ["19"], "status": "draft"}
    internal = {"releases": [dict(draft, status="completed")]}
    prod = {"releases": [{"versionCodes": ["18"], "status": "completed"}]}
    require(candidate(bundles, internal, prod, sha)["status"] == "completed", "happy path")
    require(candidate(bundles, {"releases":[draft]}, prod, sha, "draft") == draft, "initial draft")
    require(candidate(bundles, internal, {"releases": [{"versionCodes": ["19"], "status": "completed"}]}, sha) is None, "idempotence")
    def reject(b, i, p, s):
        try:
            candidate(b, i, p, s)
        except RuntimeError:
            return
        raise AssertionError("invalid candidate accepted")
    reject(bundles, {"releases":[draft]}, prod, sha)
    reject(bundles, internal, prod, "b" * 64)
    reject(bundles, internal, {"releases": [{"versionCodes": ["18"], "status": "halted"}]}, sha)
    reject(bundles, {"releases": []}, prod, sha)
    reject(bundles + [{"versionCode": 19, "sha256": sha}], internal, prod, sha)
    reject(bundles, internal, {"releases": [{"versionCodes": ["16"], "status": "completed"}]}, sha)
    require(update_copy({"title": "Star/Run", "fullDescription": "Play.\n\n" + OLD_COPY}) == "Play.\n\n" + NEW_COPY, "copy correction")
    require(update_copy({"title": "Star/Run", "fullDescription": NEW_COPY}) is None, "preserve corrected copy")
    print("Star/Run production guard tests passed")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--artifact", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    self_test()
    if a.self_test:
        return
    require(a.artifact and a.artifact.is_file() and a.output, "Signed artifact and evidence path required")
    require(os.environ.get("CONFIRM_STARRUN_V19_PRODUCTION") == "true", "Missing explicit release authorization")
    token = os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]
    expected_sha = digest(a.artifact)
    require(expected_sha == "3391d56f93718737e8d523e5e9d212a4b622ef02a32090e27fb9de379d0514db", "Unexpected signed v19 hash")
    result = {"package": PACKAGE, "versionCode": VERSION, "bundleSha256": expected_sha, "validated": False, "committed": False, "alreadyOnProduction": False}
    def record():
        a.output.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
    record()
    before = lifecycle(token)
    result["before"] = before
    target_states = [r["state"] for r in before if r["codes"] == [str(VERSION)]]
    if target_states:
        if target_states == ["RELEASE_LIFECYCLE_STATE_NOT_SENT_FOR_REVIEW"]:
            print("Already staged. Verify before submitting the pending release.")
            return
        require(len(target_states) == 1 and target_states[0] in {"RELEASE_LIFECYCLE_STATE_IN_REVIEW", "RELEASE_LIFECYCLE_STATE_APPROVED_NOT_PUBLISHED", "RELEASE_LIFECYCLE_STATE_PUBLISHED"}, "Build 19 already on Production but not submitted; stop for explicit review handling")
        result["alreadyOnProduction"] = True
        result["after"] = before
        record()
        return
    require(before == [{"codes": [str(PREVIOUS)], "state": "RELEASE_LIFECYCLE_STATE_PUBLISHED"}], "Unexpected live Production lifecycle; refusing to overwrite")
    # Do not cancel a separate ongoing review.
    require(not any(r["state"].endswith("_IN_REVIEW") and str(VERSION) not in r["codes"] for r in before), "Different production release is in review")
    edit = api(token, "/edits", "POST", {})["id"]
    require(re.fullmatch(r"[0-9]+", str(edit)), "Unexpected edit ID")
    path = "/edits/" + edit
    committed = False
    try:
        bundles = api(token, path + "/bundles").get("bundles", [])
        internal = api(token, path + "/tracks/internal")
        prod = api(token, path + "/tracks/production")
        draft = candidate(bundles, internal, prod, expected_sha)
        if draft is None:
            raise RuntimeError("Production changed after lifecycle preflight; no edit committed")
        else:
            details = api(token, path + "/details")
            require(details.get("contactWebsite", "").rstrip("/") == SITE.rstrip("/"), "Developer website no longer correct")
            listing = api(token, path + "/listings/en-US")
            require(update_copy(listing) is None, "Published ad-support listing unexpectedly needs editing; stop without changing listing")
            release = {"name": NAME, "versionCodes": [str(VERSION)], "status": "completed",
                       "releaseNotes": [{"language": "en-US", "text": "Discover 25 new flight tech upgrades and eight weapon mutations during campaign flights. Build captured fleets, missile salvos and shield combos. The final boss now fights through all three phases."}]}
            api(token, path + "/tracks/production", "PUT", {"track": "production", "releases": [release]})
            staged = api(token, path + "/tracks/production").get("releases", [])
            require(len(staged) == 1 and codes(staged[0]) == [VERSION] and staged[0].get("status") == "completed", "Staged release mismatch")
            api(token, path + ":validate", "POST", {})
            result["validated"] = True
            record()
            api(token, path + ":commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW", "POST", {})
            committed = True
            result["committed"] = True
            record()
    finally:
        if not committed:
            try:
                api(token, path, "DELETE")
            except RuntimeError:
                print("WARNING: disposable edit cleanup failed")
    result["after"] = lifecycle(token)
    record()
    require(any(str(VERSION) in r["codes"] for r in result["after"]),
            "Commit accepted but Production lifecycle has not yet exposed build 19; do not claim publication")
    if not any(str(VERSION) in r["codes"] and r["state"] in {"RELEASE_LIFECYCLE_STATE_IN_REVIEW", "RELEASE_LIFECYCLE_STATE_APPROVED_NOT_PUBLISHED", "RELEASE_LIFECYCLE_STATE_PUBLISHED"} for r in result["after"]):
        print("::warning::Build 19 committed but review submission not yet confirmed; inspect exact lifecycle before further action")

if __name__ == "__main__":
    main()
