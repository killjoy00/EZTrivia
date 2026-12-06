#!/usr/bin/env python3
"""Read-only Play access diagnosis for Deep Trouble. Never creates an edit."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PACKAGE = "com.rsm.underpressure"
CONTROL = "com.rsm.eztrivia"
PUBLISHER = "https://androidpublisher.googleapis.com/androidpublisher/v3"
REPORTING = "https://playdeveloperreporting.googleapis.com/v1beta1"
ALLOWED_STATUS = {"PERMISSION_DENIED", "NOT_FOUND", "UNAUTHENTICATED", "FAILED_PRECONDITION",
                  "INVALID_ARGUMENT", "RESOURCE_EXHAUSTED", "UNAVAILABLE"}
ALLOWED_REASONS = {"forbidden", "notFound", "permissionDenied", "applicationNotFound",
                   "packageNotFound", "appNotFound", "insufficientPermissions",
                   "accessNotConfigured", "SERVICE_DISABLED", "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
                   "IAM_PERMISSION_DENIED", "rateLimitExceeded", "notAuthorized",
                   "unauthorized", "authError", "invalid", "backendError"}

def get(url, token):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token,
                                             "Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read(2_000_000))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read(100_000))
        except (ValueError, OSError):
            return e.code, {}
    except (OSError, ValueError):
        return 0, {}

def diagnosis(status, payload):
    # Never output raw provider messages, request identifiers or account details.
    err = payload.get("error", {}) if isinstance(payload, dict) else {}
    if not isinstance(err, dict):
        err = {}
    reasons = [item.get("reason") for key in ("errors", "details")
               for item in err.get(key, []) if isinstance(item, dict)]
    return {"http": status, "status": err.get("status") if err.get("status") in ALLOWED_STATUS else None,
            "reasons": sorted({r for r in reasons if isinstance(r, str) and r in ALLOWED_REASONS})}

def tracks(token, package):
    result = {}
    for track in ("production", "internal"):
        code, body = get(f"{PUBLISHER}/applications/{package}/tracks/{track}/releases", token)
        row = diagnosis(code, body)
        if code == 200 and isinstance(body, dict):
            releases = body.get("releases", [])
            if isinstance(releases, list):
                codes = [str(a.get("versionCode")) for r in releases if isinstance(r, dict)
                         for a in r.get("activeArtifacts", []) if isinstance(a, dict)]
                row["observed_version_codes"] = sorted({int(x) for x in codes if x.isdigit()})
        result[track] = row
    return result

def accessible_apps(token):
    seen = set()
    page_token = ""
    for _ in range(20):
        query = urllib.parse.urlencode({"pageSize": 1000, **({"pageToken": page_token} if page_token else {})})
        code, body = get(f"{REPORTING}/apps:search?{query}", token)
        if code != 200 or not isinstance(body, dict) or not isinstance(body.get("apps", []), list):
            return {**diagnosis(code, body), "complete": False, "target_found": None, "control_found": None}
        seen.update(a.get("packageName") for a in body.get("apps", []) if isinstance(a, dict))
        page_token = body.get("nextPageToken", "")
        if not page_token:
            return {"http": 200, "complete": True, "target_found": PACKAGE in seen, "control_found": CONTROL in seen}
    return {"http": 200, "complete": False, "target_found": PACKAGE in seen or None,
            "control_found": CONTROL in seen or None}

def main():
    token = os.environ["PLAY_READ_TOKEN"]
    report = {"package": PACKAGE, "target_tracks": tracks(token, PACKAGE),
              "control_tracks": tracks(token, CONTROL), "accessible_apps": accessible_apps(token),
              "store_mutations": False, "allocator_complete": False}
    out = json.dumps(report, indent=2)
    Path(os.environ["RUNNER_TEMP"], "deep-trouble-play-diagnostic.json").write_text(out + "\n")
    print(out)

if __name__ == "__main__":
    main()
