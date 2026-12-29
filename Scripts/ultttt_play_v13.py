#!/usr/bin/env python3
"""UTTT v13 only: promote the exact Play-accepted internal bundle together with its listing.

The new name, short description, corrected long description, banner and screenshots go in the
same edit as the release, so Google reviews them once and they appear together. No signing,
binary upload, other apps, or version allocation. The promotion sequence is version 12's.
"""
import argparse
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

PACKAGE = "com.killjoy00.ultttt"
SOURCE = "fcd0998f46b41db342e9a8a625f9f15fa14bcac4"
VERSION = "1.1.9"
CODE = 13
PREVIOUS = 12
APP_ROOT = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PACKAGE}"
ROOT = APP_ROOT + "/edits"
LIFECYCLE = APP_ROOT + "/tracks/production/releases"
COMMIT_OPTIONS = "?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW"
INTERNAL_NAME = "UTTT 1.1.9 New name (v13)"
ARTIFACT = "UTTT-Gameplay-v13-internal-readback"

UPLOAD_ROOT = ROOT.replace("googleapis.com/", "googleapis.com/upload/", 1)
LANGUAGE = "en-US"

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

def check_listing(listing, folder):
    """Return the exact reviewed pictures, or stop before anything is opened on Google Play."""
    require(0 < len(listing.get("title", "")) <= 30, "The name must be 1 to 30 characters")
    require(0 < len(listing.get("shortDescription", "")) <= 80, "The short description must be 1 to 80 characters")
    require(listing.get("fullDescriptionChanges"), "Missing long description changes")
    pictures = {"featureGraphic": [listing["featureGraphic"]], "phoneScreenshots": listing["phoneScreenshots"]}
    require(4 <= len(pictures["phoneScreenshots"]) <= 8, "Expected four to eight screenshots")
    loaded = {}
    for kind, items in pictures.items():
        size = (1024, 500) if kind == "featureGraphic" else (1080, 1920)
        loaded[kind] = []
        for item in items:
            data = (Path(folder) / item["file"]).read_bytes()
            require(hashlib.sha256(data).hexdigest() == item["sha256"], "Picture differs from the reviewed one: " + item["file"])
            require(data[:8] == b"\x89PNG\r\n\x1a\n" and data[25] == 2 and
                    (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")) == size,
                    "Wrong picture format: " + item["file"])
            loaded[kind].append((item["sha256"], data))
    return loaded

def apply_listing(api, url, listing, pictures):
    """Stage the listing in the open edit and return what must be read back after the commit."""
    page = url + "/listings/" + LANGUAGE
    before = api("GET", page)
    full = before["fullDescription"]
    for change in listing["fullDescriptionChanges"]:
        require(full.count(change["from"]) == 1, "The long description no longer contains: " + change["from"])
        full = full.replace(change["from"], change["to"])
    require(len(full) <= 4000, "The long description is over 4000 characters")
    wanted = {"title": listing["title"], "shortDescription": listing["shortDescription"], "fullDescription": full}
    api("PATCH", page, wanted)
    upload = UPLOAD_ROOT + url[len(ROOT):] + "/listings/" + LANGUAGE
    for kind, items in pictures.items():
        api("DELETE", page + "/" + kind)
        for digest, data in items:
            image = api("POST", upload + "/" + kind + "?uploadType=media", data).get("image", {})
            require(image.get("sha256") == digest, "Google Play stored a different picture")
    return {**before, **wanted}

def read_listing(api, url, expected, pictures):
    page = url + "/listings/" + LANGUAGE
    require(api("GET", page) == expected, "Listing text differs after saving")
    for kind, items in pictures.items():
        stored = [image.get("sha256") for image in api("GET", page + "/" + kind).get("images", [])]
        require(stored == [digest for digest, _ in items], "Pictures differ after saving: " + kind)
    for kind in ("sevenInchScreenshots", "tenInchScreenshots"):
        print(kind, len(api("GET", page + "/" + kind).get("images", [])), flush=True)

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
    raw_picture = isinstance(payload, bytes)
    data = payload if payload is None or raw_picture else json.dumps(payload).encode()
    attempts = 4 if method == "GET" else 1
    for attempt in range(attempts):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + token, "Content-Type": "image/png" if raw_picture else "application/json",
            "Accept": "application/json"
        })
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise RuntimeError(f"Google Play HTTP {exc.code} on {method}: "
                                   + exc.read().decode(errors="replace")[:500]) from None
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

def run(api, request, evidence, folder, confirm=False):
    mode, digest = validate_request(request, evidence)
    pictures = check_listing(request["listing"], folder)
    require(mode != "promote" or confirm, "Production confirmation environment missing")
    result = {"package": PACKAGE, "version_code": CODE, "source_sha": SOURCE,
              "bundle_sha256": digest, "internal_run_id": request["internal_run_id"],
              "mode": mode, "validated": False, "committed": False, "production_readback": False, "listing_readback": False}
    if mode == "promote":
        before = production_lifecycle(api)
        result["lifecycle_before"] = before
        print(json.dumps({"production_lifecycle_before": before}), flush=True)
        code_on_production = [r for r in before if r["codes"] == [str(CODE)]]
        if code_on_production:
            require(len(code_on_production) == 1 and code_on_production[0]["state"] in
                    {"IN_REVIEW", "APPROVED_NOT_PUBLISHED", "PUBLISHED"},
                    "Code 13 is already recorded for Production in an unexpected state; no write")
            result["already_promoted"] = True
            result["lifecycle_after"] = before
            return result
        require(before == [{"state": "PUBLISHED", "codes": [str(PREVIOUS)]}],
                "Existing production release is not exclusively published code 12; refusing to interrupt a review")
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
        expected = apply_listing(api, url, request["listing"], pictures)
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
        read_listing(api, verify, expected, pictures)
        result["listing_readback"] = True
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
                 os.environ["PICTURES"],
                 confirm=os.environ.get("CONFIRM_PRODUCTION") == "true")
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    print("Production track readback is not a claim of public availability; verify release lifecycle separately.")

if __name__ == "__main__":
    main()
