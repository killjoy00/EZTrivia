#!/usr/bin/env python3
"""UTTT v12 only: validate/promote the exact Play-accepted internal bundle.

No signing, binary upload, app metadata edits, other apps, or version allocation.
The existing v10 promotion sequence (completed internal -> production, reread)
is preserved, including signed-artifact and exact-track verification.
"""
import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

PACKAGE = "com.killjoy00.ultttt"
SOURCE = "6aa110ca6be010968f40d3d792ad6a5268363caf"
VERSION = "1.1.8"
CODE = 12
PREVIOUS = 10
APP_ROOT = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PACKAGE}"
ROOT = APP_ROOT + "/edits"
LIFECYCLE = APP_ROOT + "/tracks/production/releases"
COMMIT_OPTIONS = "?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW"
INTERNAL_NAME = "UTTT 1.1.8 Remove Ads (v12)"
ARTIFACT = "UTTT-Gameplay-v12-internal-readback"

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def validate_request(request, evidence):
    require(request.get("repository") == "killjoy00/Ultttt" and request.get("package_name") == PACKAGE, "Wrong app")
    require(request.get("source_sha") == SOURCE and request.get("version_name") == VERSION and request.get("version_code") == CODE, "Wrong reviewed source or version")
    require(request.get("expected_current_production_code") == PREVIOUS, "Wrong prior production version")
    require(request.get("production_authorized") is True, "Owner production authorization missing")
    mode = request.get("mode")
    require(mode in ("validate", "promote"), "Invalid mode")
    run_id = request.get("internal_run_id")
    require(isinstance(run_id, str) and re.fullmatch(r"[1-9][0-9]*", run_id), "Missing exact internal run ID")
    digest = request.get("bundle_sha256")
    require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "Missing exact bundle SHA256")
    require(evidence == {
        "package": PACKAGE, "source_sha": SOURCE, "version_code": CODE,
        "version_name": VERSION, "sha256": digest, "internal": "completed",
        "production_code": PREVIOUS, "run_id": run_id
    }, "Internal readback evidence does not match release request")
    return mode, digest

def require_track(track, code):
    releases = track.get("releases", [])
    require(len(releases) == 1 and releases[0].get("status") == "completed",
            "Expected exactly one completed release, no drafts/staged rollout")
    release = releases[0]
    require({str(v) for v in release.get("versionCodes", [])} == {str(code)}, f"Expected only code {code}")
    require(release.get("userFraction") is None, "Unexpected rollout fraction")
    return release

def verify_bundle(bundles, digest):
    exact = [b for b in bundles if int(b["versionCode"]) == CODE]
    require(len(exact) == 1 and str(exact[0].get("sha256", "")).lower() == digest,
            "Play accepted bundle is absent or SHA256 differs")

def call(token, method, url, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    attempts = 4 if method == "GET" else 1
    for attempt in range(attempts):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + token, "Content-Type": "application/json",
            "Accept": "application/json"
        })
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise RuntimeError(f"Google Play HTTP {exc.code} on {method}") from None
            time.sleep(2 ** attempt)
        except (TimeoutError, urllib.error.URLError):
            if attempt == attempts - 1:
                raise RuntimeError(f"Google Play network error on {method}") from None
            time.sleep(2 ** attempt)

def production_lifecycle(api):
    data = api("GET", LIFECYCLE)
    rows = data.get("releases")
    require(isinstance(rows, list), "Production lifecycle read unavailable")
    releases = []
    for row in rows:
        require(row.get("track") == "production", "Unexpected track in production lifecycle")
        raw = row.get("releaseLifecycleState", "")
        require(raw.startswith("RELEASE_LIFECYCLE_STATE_"), "Unknown Play lifecycle")
        releases.append({"state": raw.removeprefix("RELEASE_LIFECYCLE_STATE_"),
                         "codes": sorted(str(a["versionCode"]) for a in row.get("activeArtifacts", []))})
    return releases

def run(api, request, evidence, confirm=False):
    mode, digest = validate_request(request, evidence)
    require(mode != "promote" or confirm, "Production confirmation environment missing")
    result = {"package": PACKAGE, "version_code": CODE, "source_sha": SOURCE,
              "bundle_sha256": digest, "internal_run_id": request["internal_run_id"],
              "mode": mode, "validated": False, "committed": False, "production_readback": False}
    if mode == "promote":
        before = production_lifecycle(api)
        result["lifecycle_before"] = before
        print(json.dumps({"production_lifecycle_before": before}), flush=True)
        code_on_production = [r for r in before if r["codes"] == [str(CODE)]]
        if code_on_production:
            require(len(code_on_production) == 1 and code_on_production[0]["state"] in
                    {"IN_REVIEW", "APPROVED_NOT_PUBLISHED", "PUBLISHED"},
                    "Code 12 is already recorded for Production in an unexpected state; no write")
            result["already_promoted"] = True
            result["lifecycle_after"] = before
            return result
        require(before == [{"state": "PUBLISHED", "codes": [str(PREVIOUS)]}],
                "Existing production release is not exclusively published code 10; refusing to interrupt a review")
    edit = api("POST", ROOT, {})["id"]
    url = ROOT + "/" + edit
    commit_started = False
    try:
        verify_bundle(api("GET", url + "/bundles").get("bundles", []), digest)
        internal = require_track(api("GET", url + "/tracks/internal"), CODE)
        require(internal.get("name") == INTERNAL_NAME, "Internal release name/provenance mismatch")
        production = api("GET", url + "/tracks/production")
        # Idempotent readback: never publish a second time if already completed.
        if any(str(CODE) in map(str, r.get("versionCodes", [])) for r in production.get("releases", [])):
            require_track(production, CODE)
            result["production_readback"] = True
            result["already_promoted"] = True
            return result
        require_track(production, PREVIOUS)
        notes = internal.get("releaseNotes", [])
        require(any(n.get("language") == "en-US" and 0 < len(n.get("text", "")) <= 500 for n in notes),
                "Exact internal release notes missing")
        release = {"track": "production", "releases": [{
            "name": INTERNAL_NAME, "versionCodes": [str(CODE)], "status": "completed",
            "releaseNotes": notes
        }]}
        api("PUT", url + "/tracks/production", release)
        api("POST", url + ":validate", {})
        result["validated"] = True
        if mode == "validate":
            return result
        # Never retry a commit. If its outcome is ambiguous, audit before rerun.
        commit_started = True
        api("POST", url + ":commit" + COMMIT_OPTIONS)
        print(json.dumps({"committed": True, "version_code": CODE}), flush=True)
        result["committed"] = True
    finally:
        if not commit_started:
            api("DELETE", url)
    verify = ROOT + "/" + api("POST", ROOT, {})["id"]
    try:
        verify_bundle(api("GET", verify + "/bundles").get("bundles", []), digest)
        require_track(api("GET", verify + "/tracks/internal"), CODE)
        require_track(api("GET", verify + "/tracks/production"), CODE)
        result["production_readback"] = True
    finally:
        api("DELETE", verify)
    result["lifecycle_after"] = production_lifecycle(api)
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("request", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    token = os.environ["PLAY_TOKEN"]
    result = run(lambda method, url, payload=None: call(token, method, url, payload),
                 json.loads(args.request.read_text()), json.loads(args.evidence.read_text()),
                 confirm=os.environ.get("CONFIRM_PRODUCTION") == "true")
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    print("Production track readback is not a claim of public availability; verify release lifecycle separately.")

if __name__ == "__main__":
    main()
