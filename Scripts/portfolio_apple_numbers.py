#!/usr/bin/env python3
"""Copy Apple's daily App Store reports into the owner's private Google Sheet.

This repository is public. Figures go only to the sheet. Logs carry a check
name, an HTTP status and a fixed outcome word (see portfolio_numbers_access).

Apple's rules this follows (developer.apple.com/documentation/analytics-reports):
- Each instance holds the full records for one or more dates. A later
  processingDate replaces an earlier one for the same date; never add them up.
- Column positions may change, so columns are found by name. Values are not
  case sensitive.
- "Standard" reports hold true counts. "Detailed" ones add noise and drop
  groups under five people, so they are not used for these small apps.
- Instances are deleted after 35 days. Older dates need a one-time snapshot.
"""
import csv
import gzip
import hashlib
import io
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import portfolio_apple_sales as sales
from portfolio_apple_status import token as apple_token
from portfolio_numbers_access import APPLE, APPS, call, find_app, outcome, report
from portfolio_numbers_sheet import GAMES, Sheet, sheet_id

DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
SOURCE = re.compile(r"Apple (\w+) (daily|history) (\d{4}-\d{2}-\d{2})")
MAX_BYTES = 200_000_000


def version(source):
    """(what it covers, how new it is). On a tie, daily beats history."""
    found = SOURCE.fullmatch(source)
    return found and ((found[1], found[2]), (found[3], found[2] == "daily"))


def open_sheet(where, bearer, http=call):
    return Sheet(where, bearer, "App Store", version, http)


class FormatChanged(Exception):
    """Apple's file does not look like its documentation."""


def number(text):
    try:
        return float(text or 0)
    except ValueError:
        raise FormatChanged from None


def downloads(row):
    count, kind = number(row["counts"]), row["download type"]
    if kind == "first-time download":
        yield "Downloads", count
        if row["source type"] == "app store search":
            yield "Downloads from search", count
    elif kind == "redownload":
        yield "Redownloads", count


def engagement(row):
    count, event = number(row["counts"]), row["event"]
    if event == "impression":
        yield "Impressions", count
        if row["source type"] == "app store search":
            yield "Impressions from search", count
    elif event == "page view" and row["page type"] in ("product page", "store sheet"):
        yield "Store page views", count


def purchases(row):
    yield "Revenue (USD)", number(row["sales in usd"])
    yield "Proceeds (USD)", number(row["proceeds in usd"])


# key: (category, accepted report names, columns needed, metrics, row reader)
REPORTS = {
    "downloads": ("COMMERCE", {"app downloads standard", "app store downloads standard"},
                  {"download type", "source type", "counts"},
                  ("Downloads", "Downloads from search", "Redownloads"), downloads),
    "engagement": ("APP_STORE_ENGAGEMENT", {"app store discovery and engagement standard"},
                   {"event", "page type", "source type", "counts"},
                   ("Impressions", "Impressions from search", "Store page views"), engagement),
    "purchases": ("COMMERCE", {"app store purchases standard"},
                  {"sales in usd", "proceeds in usd"},
                  ("Revenue (USD)", "Proceeds (USD)"), purchases),
}


def parse(key, files, app):
    """Total one instance: {date: {metric: value}}. A listed date with no
    matching events is a real zero, so every metric is filled in."""
    _, _, columns, metrics, reader = REPORTS[key]
    days = {}
    for raw in files:
        lines = io.StringIO(raw.decode("utf-8-sig"), newline="")
        header = lines.readline()
        names = [n.strip().casefold() for n in next(csv.reader(
            [header], delimiter="\t" if "\t" in header else ","), [])]
        if not (columns | {"date", "app apple identifier"}) <= set(names):
            raise FormatChanged
        for values in csv.reader(lines, delimiter="\t" if "\t" in header else ","):
            if not values:
                continue
            if len(values) != len(names):
                raise FormatChanged
            row = {n: v.strip().casefold() for n, v in zip(names, values)}
            if row["app apple identifier"] != str(app):
                continue
            if not DAY.fullmatch(row["date"]):
                raise FormatChanged
            totals = days.setdefault(row["date"], dict.fromkeys(metrics, 0.0))
            for metric, amount in reader(row):
                totals[metric] += amount
    return days


def fetch(url):
    """Download one report file. The signed URL is never printed."""
    if urllib.parse.urlsplit(url).scheme != "https":
        return 0, b""
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            return response.status, response.read(MAX_BYTES)
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except OSError:
        return 0, b""


def items(status, doc):
    return (doc or {}).get("data") or [] if status == 200 else []


def instance_files(instance, bearer, http, get):
    """Every segment of an instance, or None if any part fails."""
    status, doc = http(f"{APPLE}/analyticsReportInstances/{instance}/segments?limit=200", bearer)
    if status != 200 or (doc or {}).get("links", {}).get("next"):
        return status, None
    files = []
    for segment in items(status, doc):
        info = segment.get("attributes", {})
        got, raw = get(str(info.get("url", "")))
        if got != 200:
            return got, None
        checksum = str(info.get("checksum") or "").lower()
        if checksum and hashlib.md5(raw).hexdigest() != checksum:
            return got, None
        if raw[:2] == b"\x1f\x8b":
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as packed:
                raw = packed.read(MAX_BYTES)
        files.append(raw)
    return status, files


def collect(name, app, request, kind, seen, bearer, http, get):
    """New figures from one report request, oldest first.

    Returns {report key: (outcome, status, [(processed, {date: totals})])}.
    """
    results = {}
    for key, (category, accepted, *_) in REPORTS.items():
        status, doc = http(f"{APPLE}/analyticsReportRequests/{request}/reports?" + urllib.parse.urlencode(
            {"filter[category]": category, "limit": 200}), bearer)
        if status != 200:
            results[key] = (outcome(status), status, [])
            continue
        match = [r["id"] for r in items(status, doc)
                 if str(r.get("attributes", {}).get("name", "")).casefold() in accepted]
        if not match:
            # An empty list means Apple is still preparing the first reports.
            results[key] = ("no_report" if items(status, doc) else "waiting", status, [])
            continue
        status, doc = http(f"{APPLE}/analyticsReports/{match[0]}/instances?" + urllib.parse.urlencode(
            {"filter[granularity]": "DAILY", "limit": 200}), bearer)
        if status != 200:
            results[key] = (outcome(status), status, [])
            continue
        found = sorted((str(i.get("attributes", {}).get("processingDate")), i["id"]) for i in items(status, doc))
        if not found:
            results[key] = ("waiting", status, [])
            continue
        batches, result = [], "current"
        for processed, instance in found:
            if not DAY.fullmatch(processed):
                result = "format"
                break
            if (processed, kind == "daily") <= seen.get((name, (key, kind)), ("", False)):
                continue
            status, files = instance_files(instance, bearer, http, get)
            if files is None:
                result = "error"
                break
            try:
                batches.append((processed, parse(key, files, app)))
            except (FormatChanged, UnicodeDecodeError, OSError, EOFError, csv.Error):
                result = "format"
                break
            result = "updated"
        results[key] = (result, status, batches)
    return results


def run(sheet, bearer, http=call, get=fetch, get_sales=sales.fetch):
    """Return True when nothing needs a person's attention."""
    status = sheet.load()
    if status != 200:
        report("google sheet read", status, outcome(status))
        return False
    good = sales.run(sheet, bearer, http, get_sales)
    for app_key, bundle in APPS.items():
        game = GAMES[app_key]
        status, app = find_app(bundle, bearer, http)
        if app is None:
            report(f"apple {app_key}", status, outcome(status))
            good = False
            continue
        status, doc = http(f"{APPLE}/apps/{app}/analyticsReportRequests?limit=50", bearer)
        if status != 200:
            report(f"apple {app_key}", status, outcome(status))
            good = False
            continue
        requests = {"daily": [], "history": []}
        for row in items(status, doc):
            info = row.get("attributes", {})
            if info.get("accessType") == "ONGOING" and not info.get("stoppedDueToInactivity"):
                requests["daily"].append(row["id"])
            elif info.get("accessType") == "ONE_TIME_SNAPSHOT":
                requests["history"].append(row["id"])
        if not requests["daily"]:
            report(f"apple {app_key} daily", status, "stopped")
            good = False
        if not requests["history"]:
            made, _ = http(APPLE + "/analyticsReportRequests", bearer, body={"data": {
                "type": "analyticsReportRequests", "attributes": {"accessType": "ONE_TIME_SNAPSHOT"},
                "relationships": {"app": {"data": {"type": "apps", "id": app}}}}})
            # History is a bonus: a refusal is shown but does not fail the run.
            report(f"apple {app_key} history", made, "requested" if made == 201 else outcome(made))
        for kind, ids in requests.items():
            for request in ids:
                found = collect(game, app, request, kind, sheet.seen, bearer, http, get)
                for key, (result, status, batches) in found.items():
                    for processed, days in batches:
                        sheet.add(game, days, f"Apple {key} {kind} {processed}")
                    report(f"apple {app_key} {kind} {key}", status, result)
                    good &= result in ("updated", "current", "waiting") or kind == "history"
    status = sheet.save()
    report("google sheet write", status, outcome(status))
    return good and status == 200


def main():
    where = sheet_id()
    if not where:
        return
    try:
        bearer = apple_token()
    except Exception:
        raise SystemExit("Apple authentication configuration unavailable") from None
    if not run(open_sheet(where, os.environ["GOOGLE_ACCESS_TOKEN"]), bearer):
        raise SystemExit("Some App Store numbers could not be updated; see the outcomes above")


if __name__ == "__main__":
    main()
