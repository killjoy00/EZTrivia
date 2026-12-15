#!/usr/bin/env python3
"""UTTT v12 only: validate/promote the exact Play-accepted internal bundle.

No signing, binary upload, app metadata edits, other apps, or version allocation.
The existing v10 promotion sequence (completed internal -> production, reread)
is preserved; artifact digest, validation and device-acceptance checks added.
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
ROOT = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PACKAGE}/edits"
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
    if mode == "promote":
        acceptance = request.get("device_acceptance")
        require(isinstance(acceptance, dict) and acceptance.get("passed") is True, "Device acceptance not recorded")
        require(acceptance.get("bundle_sha256") == digest, "Acceptance is for a different artifact")
        require(isinstance(acceptance.get("evidence_url"), str) and re.fullmatch(
            r"https://github\.com/killjoy00/(?:Ultttt|EZTrivia)/(?:issues|pull)/[1-9][0-9]*(?:#issuecomment-[1-9][0-9]*)?",
            acceptance["evidence_url"]), "Missing device acceptance evidence link")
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

def run(api, request, evidence, confirm=False):
    mode, digest = validate_request(request, evidence)
    require(mode != "promote" or confirm, "Production confirmation environment missing")
    result = {"package": PACKAGE, "version_code": CODE, "source_sha": SOURCE,
              "bundle_sha256": digest, "internal_run_id": request["internal_run_id"],
              "mode": mode, "validated": False, "committed": False, "production_readback": False}
    edit = api("POST", ROOT, {})["id"]
    url = ROOT + "/" + edit
    committed = False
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
        api("POST", url + ":commit", {})
        committed = True
        result["committed"] = True
    finally:
        if not committed:
            api("DELETE", url)
    verify = ROOT + "/" + api("POST", ROOT, {})["id"]
    try:
        verify_bundle(api("GET", verify + "/bundles").get("bundles", []), digest)
        require_track(api("GET", verify + "/tracks/internal"), CODE)
        require_track(api("GET", verify + "/tracks/production"), CODE)
        result["production_readback"] = True
    finally:
        api("DELETE", verify)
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
