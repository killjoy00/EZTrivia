#!/usr/bin/env python3
"""Check which store numbers the existing keys can read, without printing any.

This repository is public, so logs only ever contain an allowlisted check name,
an HTTP status and a fixed outcome word, plus the service account's address
encrypted to a key given for one manual run. Response bodies are never printed,
saved or raised. The only write is `apple --request-reports`, which asks Apple
to start generating the daily analytics reports for our own apps.
"""
import argparse
import base64
import datetime as dt
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from portfolio_apple_status import token as apple_token

APPLE = "https://api.appstoreconnect.apple.com/v1"
ADMOB = "https://admob.googleapis.com/v1"
PUBLISHER = "pub-1217971050094766"  # Public: it is in app-ads.txt.
ADMOB_SCOPES = {"https://www.googleapis.com/auth/admob.readonly",
                "https://www.googleapis.com/auth/admob.report"}
APPS = {"pack-one": "pro.packone.app", "ez-trivia": "com.rsm.eztrivia",
        "ultimate-ttt": "com.killjoy00.ultttt", "gold-rush": "com.killjoy00.goldrush",
        "pop-legends": "com.rsm.poplegends", "star-run": "com.rsm.starrun"}
OUTCOMES = {"ok", "denied", "not_found", "api_off", "needs_id", "needs_scope", "no_secret",
            "exists", "requested", "error", "waiting", "updated", "current", "stopped",
            "format", "no_report", "empty"}
RESOURCE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def call(url, bearer=None, body=None, form=None):
    """Return (status, parsed JSON or None). Status 0 means no HTTP answer."""
    headers = {"Accept": "application/json"}
    data = None
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method="GET" if data is None else "POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, raw = response.status, response.read(50_000_000)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(200_000)
    except OSError:
        return 0, None
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


def outcome(status):
    if 200 <= status < 300:
        return "ok"
    return {401: "denied", 403: "denied", 404: "not_found"}.get(status, "error")


def report(name, status, result):
    """Print one result. Everything here is allowlisted."""
    if not re.fullmatch(r"[a-z0-9-]+(?: [a-z0-9-]+)*", name) or result not in OUTCOMES:
        raise SystemExit("Refusing to print an unexpected value")
    print(f"{name}: {result} (HTTP {int(status)})")
    return result


def find_app(bundle, bearer, http):
    status, doc = http(APPLE + "/apps?" + urllib.parse.urlencode(
        {"filter[bundleId]": bundle, "fields[apps]": "bundleId", "limit": 5}), bearer)
    if status != 200:
        return status, None
    for row in (doc or {}).get("data", []):
        if row.get("attributes", {}).get("bundleId") == bundle and RESOURCE.fullmatch(str(row.get("id"))):
            return status, row["id"]
    return 404, None


def apple(bearer, vendor, create, http=call):
    results = {}
    for key, bundle in APPS.items():
        name = f"apple analytics {key}"
        status, app = find_app(bundle, bearer, http)
        if app is None:
            results[key] = report(name, status, outcome(status))
            continue
        status, doc = http(f"{APPLE}/apps/{app}/analyticsReportRequests?" + urllib.parse.urlencode(
            {"filter[accessType]": "ONGOING", "limit": 10}), bearer)
        if status != 200:
            results[key] = report(name, status, outcome(status))
            continue
        # Apple stops a request nobody downloads from; a stopped one is not usable.
        live = [r for r in (doc or {}).get("data", [])
                if not r.get("attributes", {}).get("stoppedDueToInactivity")]
        if live or not create:
            results[key] = report(name, status, "exists" if live else "ok")
            continue
        status, _ = http(APPLE + "/analyticsReportRequests", bearer, body={"data": {
            "type": "analyticsReportRequests", "attributes": {"accessType": "ONGOING"},
            "relationships": {"app": {"data": {"type": "apps", "id": app}}}}})
        results[key] = report(name, status, "requested" if status == 201 else outcome(status))
    if not vendor:
        results["sales"] = report("apple sales", 0, "needs_id")
    else:
        day = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).strftime("%Y-%m-%d")
        status, _ = http(APPLE + "/salesReports?" + urllib.parse.urlencode(
            {"filter[frequency]": "DAILY", "filter[reportType]": "SALES",
             "filter[reportSubType]": "SUMMARY", "filter[reportDate]": day,
             "filter[vendorNumber]": vendor}), bearer)
        results["sales"] = report("apple sales", status, outcome(status))
    return results


def google(bearer, bucket, http=call):
    results = {}
    if not bucket:
        results["play"] = report("play reports", 0, "needs_id")
    else:
        name = bucket.removeprefix("gs://").strip("/").split("/")[0]
        status, _ = http("https://storage.googleapis.com/storage/v1/b/" + urllib.parse.quote(name, safe="")
                         + "/o?maxResults=1&prefix=stats/installs/", bearer)
        results["play"] = report("play reports", status, outcome(status))
    # A sheet that cannot exist: 404 proves the Sheets API is on for this key's
    # project, so a private sheet could be the destination for the numbers.
    status, doc = http("https://sheets.googleapis.com/v4/spreadsheets/portfolio-access-check"
                       "?fields=spreadsheetId", bearer)
    off = status == 403 and "SERVICE_DISABLED" in json.dumps(doc)
    results["sheets"] = report("google sheets", status,
                               "api_off" if off else "ok" if status == 404 else outcome(status))
    return results


def admob_token(raw, http=call):
    """Turn the owner's saved sign-in into a short-lived token, or report why not."""
    try:
        creds = json.loads(raw)
        creds = creds.get("installed") or creds.get("web") or creds
        form = {k: creds[k] for k in ("client_id", "client_secret", "refresh_token")}
    except (ValueError, KeyError, AttributeError):
        return None, report("admob report", 0, "no_secret")
    status, doc = http("https://oauth2.googleapis.com/token",
                       form={**form, "grant_type": "refresh_token"})
    bearer = (doc or {}).get("access_token")
    if status != 200 or not bearer:
        return None, report("admob sign-in", status, "denied" if status in (400, 401) else "error")
    if not ADMOB_SCOPES & set(str(doc.get("scope", "")).split()):
        return None, report("admob report", status, "needs_scope")
    return bearer, "ok"


def admob(raw, publisher, http=call):
    bearer, result = admob_token(raw, http)
    if not bearer:
        return result
    end = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    day = {"year": end.year, "month": end.month, "day": end.day}
    status, _ = http(f"{ADMOB}/accounts/{publisher}/networkReport:generate", bearer, body={
        "reportSpec": {"dateRange": {"startDate": day, "endDate": day},
                       "dimensions": ["APP"], "metrics": ["ESTIMATED_EARNINGS"]}})
    return report("admob report", status, outcome(status))


def manual_input(name, env=os.environ):
    """Read a manual run's input from the event file, not through `env:`,
    because Actions prints step environments in this public repository's logs."""
    try:
        with open(env.get("GITHUB_EVENT_PATH", ""), encoding="utf-8") as handle:
            return str((json.load(handle).get("inputs") or {}).get(name) or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def reports_bucket(env=os.environ):
    return env.get("PLAY_REPORTS_BUCKET", "").strip() or manual_input("play_reports_bucket", env)


def seal(text, public_key):
    """Encrypt a short value to a base64 DER RSA public key."""
    with tempfile.NamedTemporaryFile(suffix=".der") as handle:
        handle.write(base64.b64decode(public_key, validate=True))
        handle.flush()
        done = subprocess.run(
            ["openssl", "pkeyutl", "-encrypt", "-pubin", "-keyform", "DER", "-inkey", handle.name,
             "-pkeyopt", "rsa_padding_mode:oaep"], input=text.encode(), capture_output=True, check=True)
    return base64.b64encode(done.stdout).decode()


def sealed_account(bearer, public_key, http=call):
    """Print the service account's address so that only the key holder can read
    it. It is needed once, to share the private numbers sheet with it."""
    status, doc = http("https://oauth2.googleapis.com/tokeninfo", form={"access_token": bearer})
    email = str((doc or {}).get("email", ""))
    if status != 200 or not email.endswith(".gserviceaccount.com"):
        return report("google account", status, "error")
    try:
        print("google account sealed: " + seal(email, public_key))
    except (ValueError, OSError, subprocess.CalledProcessError):
        return report("google account", status, "error")
    return report("google account", status, "ok")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("apple", "google", "admob"))
    parser.add_argument("--request-reports", action="store_true",
                        help="Apple only: start daily report generation where it is missing.")
    args = parser.parse_args()
    env = os.environ.get
    if args.source == "apple":
        try:
            bearer = apple_token()
        except Exception:
            raise SystemExit("Apple authentication configuration unavailable") from None
        apple(bearer, env("ASC_VENDOR_NUMBER", "").strip(), args.request_reports)
    elif args.source == "google":
        google(os.environ["GOOGLE_ACCESS_TOKEN"], reports_bucket())
        key = manual_input("seal_public_key")
        if key:
            sealed_account(os.environ["GOOGLE_ACCESS_TOKEN"], key)
    else:
        admob(env("ADMOB_OAUTH_CREDENTIALS_JSON", ""), PUBLISHER)


if __name__ == "__main__":
    main()
