#!/usr/bin/env python3
"""Send the already-promoted, owner-authorized Star/Run v17 for Play review.

Uses the existing signed artifact and the same package-scoped edit API as
promotion. Does not upload, alter declarations, change versions, or cancel
a review. Google's commit API submits pending Console changes for this app;
we explicitly set changesNotSentForReview=false and preserve the exact track.
"""
import argparse
import json
import os
import re
import time
from pathlib import Path

from promote_starrun_v17 import api, codes, digest, lifecycle, require, PACKAGE, VERSION, PREVIOUS, NAME

PREFIX = "RELEASE_LIFECYCLE_STATE_"
PENDING = PREFIX + "NOT_SENT_FOR_REVIEW"
SENT = {PREFIX + state for state in ("IN_REVIEW", "APPROVED_NOT_PUBLISHED", "PUBLISHED")}

def review_state(releases):
    matches = [r for r in releases if r["codes"] == [str(VERSION)]]
    require(len(matches) == 1, "Exact Production build 17 is not uniquely present")
    for r in releases:
        if r is matches[0]:
            continue
        require(r["codes"] == [str(PREVIOUS)] and r["state"] == PREFIX + "PUBLISHED",
                "Unexpected additional Production release; refusing to send it")
    state = matches[0]["state"]
    require(state in SENT or state == PENDING, "Build 17 is not in a review-ready lifecycle state: " + state)
    return state

def verified_track(bundles, prod, sha):
    matching = [b for b in bundles if int(b["versionCode"]) == VERSION]
    require(len(matching) == 1 and matching[0].get("sha256", "").lower() == sha,
            "Accepted Play bundle does not match the exact signed build 17")
    releases = prod.get("releases", [])
    require(len(releases) == 1 and codes(releases[0]) == [VERSION] and
            releases[0].get("name") == NAME and releases[0].get("status") == "completed",
            "Pending edit does not contain exactly the promoted build 17; refusing to replace track")
    return {"track": "production", "releases": releases}

def self_test():
    pending = {"codes": ["17"], "state": PENDING}
    previous = {"codes": ["16"], "state": PREFIX + "PUBLISHED"}
    require(review_state([pending, previous]) == PENDING, "Pending release")
    require(review_state([{"codes": ["17"], "state": PREFIX + "IN_REVIEW"}, previous]) in SENT, "Already submitted")
    require(review_state([{"codes": ["17"], "state": PREFIX + "PUBLISHED"}]) in SENT, "Published")
    sha = "a" * 64
    bundles = [{"versionCode": 17, "sha256": sha}]
    prod = {"track": "production", "releases": [{"name": NAME, "versionCodes": ["17"], "status": "completed"}]}
    require(verified_track(bundles, prod, sha) == prod, "Exact unchanged track")
    def rejects(fn):
        try:
            fn()
        except RuntimeError:
            return
        raise AssertionError("Guard accepted incorrect state")
    rejects(lambda: review_state([previous]))
    rejects(lambda: review_state([pending, {"codes": ["18"], "state": PENDING}]))
    rejects(lambda: review_state([{"codes": ["17"], "state": PREFIX + "NOT_APPROVED"}]))
    rejects(lambda: verified_track(bundles, prod, "b" * 64))
    rejects(lambda: verified_track(bundles, {"releases": [{"name": NAME, "versionCodes": ["16"], "status": "completed"}]}, sha))
    print("Star/Run review submission guard tests passed")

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
    require(os.environ.get("CONFIRM_STARRUN_V17_REVIEW") == "true", "Missing explicit review authorization")
    token = os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]
    sha = digest(a.artifact)
    require(sha == "a77c0a67e30e5f00f0d7f93e9df6749ab79c4652d94542b3b0921e02e5be0671", "Unexpected signed v17 hash")
    result = {"package": PACKAGE, "versionCode": VERSION, "bundleSha256": sha, "validated": False,
              "committed": False, "submitted": False}
    def record():
        a.output.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2), flush=True)
    result["before"] = lifecycle(token)
    state = review_state(result["before"])
    record()
    if state in SENT:
        result["after"] = result["before"]
        result["submitted"] = True
        result["alreadySubmitted"] = True
        record()
        return
    edit = str(api(token, "/edits", "POST", {})["id"])
    require(re.fullmatch(r"[0-9]+", edit), "Unexpected edit ID")
    path = "/edits/" + edit
    committed = False
    try:
        bundles = api(token, path + "/bundles").get("bundles", [])
        prod = api(token, path + "/tracks/production")
        unchanged = verified_track(bundles, prod, sha)
        # Google's documented edit/commit mechanism sends pending Console
        # changes for review. Reassert the identical Production release,
        # preserving every release field and the bundle; never cancel review.
        api(token, path + "/tracks/production", "PUT", unchanged)
        staged = api(token, path + "/tracks/production")
        require(verified_track(bundles, staged, sha) == unchanged, "Track changed unexpectedly")
        api(token, path + ":validate", "POST")
        result["validated"] = True
        record()
        api(token, path + ":commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW", "POST")
        committed = True
        result["committed"] = True
        record()
    finally:
        if not committed:
            try:
                api(token, path, "DELETE")
            except RuntimeError:
                print("WARNING: disposable edit cleanup failed")
    # The API can be eventually consistent. Bounded readback only, no
    # repeated commits, no upload, no cancellation, no invented submission.
    for attempt in range(7):
        result["after"] = lifecycle(token)
        state = review_state(result["after"])
        result["submitted"] = state in SENT
        record()
        if result["submitted"]:
            return
        if attempt < 6:
            time.sleep(10)
    raise RuntimeError("Play still reports NOT_SENT_FOR_REVIEW after explicit submission commit; Console action may be required. No further writes made.")

if __name__ == "__main__":
    main()
