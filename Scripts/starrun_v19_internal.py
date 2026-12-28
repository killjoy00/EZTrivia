"""Activate only the existing Star/Run 19 draft for the existing internal track."""
import os
import re
import sys
import time
from pathlib import Path
from promote_starrun_v19 import api, candidate, codes, digest, lifecycle, require
from starrun_remove_ads import configure

SIGNED_SHA = "3391d56f93718737e8d523e5e9d212a4b622ef02a32090e27fb9de379d0514db"
PUBLISHED = "RELEASE_LIFECYCLE_STATE_PUBLISHED"


def checked_release(bundles, internal, prod, sha):
    releases = internal.get("releases", [])
    targets = [r for r in releases if codes(r) == [19]]
    require(len(targets) == 1, "Expected one internal build 19")
    for other in releases:
        if other is not targets[0]:
            require(codes(other) in ([2], [18]) and other.get("status") == "completed",
                    "Unexpected additional internal release")
    status = targets[0].get("status")
    require(status in {"draft", "completed"}, "Unexpected internal state")
    release = candidate(bundles, internal, prod, sha, status)
    require(release is not None, "Unexpected production version")
    if status == "completed":
        return None
    return {"track":"internal", "releases":[dict(release, status="completed")]}


def activate(token, sha):
    current = lifecycle(token)
    if any(r["codes"] == ["19"] for r in current):
        require(any(r == {"codes":["19"], "state":PUBLISHED} for r in lifecycle(token, "internal")),
                "Production moved without the expected internal release")
        return
    require(current == [{"codes":["18"], "state":PUBLISHED}], "Unexpected production lifecycle")
    edit = str(api(token, "/edits", "POST", {})["id"])
    require(re.fullmatch("[0-9]+", edit), "Bad edit ID")
    path = "/edits/" + edit
    committed = False
    try:
        bundles = api(token, path + "/bundles")["bundles"]
        prod = api(token, path + "/tracks/production")
        target = checked_release(bundles, api(token, path + "/tracks/internal"), prod, sha)
        if target:
            api(token, path + "/tracks/internal", "PUT", target)
            staged = api(token, path + "/tracks/internal")
            require(checked_release(bundles, staged, prod, sha) is None, "Internal release did not stage")
            require(api(token, path + "/tracks/production") == prod, "Production changed")
            api(token, path + ":validate", "POST", {})
            api(token, path + ":commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW", "POST", {})
            committed = True
            print("Committed internal track 19", flush=True)
    finally:
        if not committed:
            api(token, path, "DELETE")
    for _ in range(30):
        releases = lifecycle(token, "internal")
        print("Internal lifecycle", releases, flush=True)
        if {"codes":["19"], "state":PUBLISHED} in releases:
            return
        time.sleep(20)
    raise RuntimeError("Internal publication still pending. No production change.")


def verify_product(fn=configure, pause=time.sleep):
    for attempt in range(11):
        try:
            fn()
            return
        except RuntimeError as error:
            if "request billing permission" not in str(error).lower() or attempt == 10:
                raise
            print("Waiting for Play to recognize billing permission", flush=True)
            pause(30)


if __name__ == "__main__":
    require(os.getenv("CONFIRM_STARRUN_INTERNAL") == "19", "Explicit build 19 authorization required")
    sha = digest(Path(sys.argv[1]))
    require(sha == SIGNED_SHA, "Signed artifact mismatch")
    activate(os.environ["GOOGLE_PLAY_ACCESS_TOKEN"], sha)
    verify_product()
