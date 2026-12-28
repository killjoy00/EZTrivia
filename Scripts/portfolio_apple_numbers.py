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
import datetime as dt
import gzip
import hashlib
import io
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from portfolio_apple_status import token as apple_token
from portfolio_numbers_access import APPLE, APPS, call, find_app, manual_input, outcome, report

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"
STORE = "App Store"
GAMES = {"pack-one": "Pack One", "ez-trivia": "EZ Trivia", "ultimate-ttt": "Ultimate Tic/Tac/Toe",
         "gold-rush": "Gold Rush", "pop-legends": "Pop Legends", "star-run": "Star/Run"}
EPOCH = dt.date(1899, 12, 30)  # Day zero of Google Sheets date numbers.
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
SOURCE = re.compile(r"Apple (\w+) (daily|history) (\d{4}-\d{2}-\d{2})")
MAX_BYTES = 200_000_000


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
            if processed <= seen.get((name, key, kind), ""):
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


class Sheet:
    """The Data tab: Date, Store, Game, Metric, Value, Source report."""

    def __init__(self, sheet_id, bearer, http=call):
        self.base = SHEETS + urllib.parse.quote(sheet_id, safe="")
        self.bearer, self.http = bearer, http
        self.rows, self.next_row, self.seen, self.changed = {}, 2, {}, {}

    def load(self):
        status, doc = self.http(self.base + "/values/" + urllib.parse.quote("Data!A2:F", safe="")
                                + "?valueRenderOption=UNFORMATTED_VALUE&dateTimeRenderOption=SERIAL_NUMBER",
                                self.bearer)
        if status != 200:
            return status
        # A real answer always names its range, even for an empty tab. Without
        # it the reply was cut short, and writing would overwrite old rows.
        if not isinstance(doc, dict) or "range" not in doc:
            return 0
        values = doc.get("values", [])
        self.next_row = len(values) + 2
        for position, row in enumerate(values, 2):
            if len(row) < 6 or row[1] != STORE or not isinstance(row[0], (int, float)):
                continue
            source = SOURCE.fullmatch(str(row[5]))
            if not source:
                continue
            key, kind, processed = source.groups()
            self.rows[(int(row[0]), row[2], row[3])] = (position, processed, kind)
            mark = (row[2], key, kind)
            self.seen[mark] = max(self.seen.get(mark, ""), processed)
        return status

    def add(self, game, key, kind, processed, days):
        """Queue figures unless the sheet already has a newer version."""
        for day, totals in days.items():
            serial = (dt.date.fromisoformat(day) - EPOCH).days
            for metric, value in totals.items():
                where = (serial, game, metric)
                position, had, had_kind = self.rows.get(where, (None, "", "history"))
                # On a tie the daily report wins over the one-time history.
                if (processed, kind == "daily") < (had, had_kind == "daily"):
                    continue
                if position is None:
                    position, self.next_row = self.next_row, self.next_row + 1
                self.rows[where] = (position, processed, kind)
                self.changed[position] = [serial, STORE, game, metric, round(value, 2),
                                          f"Apple {key} {kind} {processed}"]

    def save(self):
        """One all-or-nothing write, so a failed run is simply repeated."""
        if not self.changed:
            return 200
        status, doc = self.http(self.base + "?fields=sheets.properties", self.bearer)
        tab = next((s["properties"] for s in (doc or {}).get("sheets", [])
                    if s["properties"].get("title") == "Data"), None)
        if status != 200 or tab is None:
            return status if status != 200 else 404
        short = max(self.changed) - tab["gridProperties"]["rowCount"]
        if short > 0:
            status, _ = self.http(self.base + ":batchUpdate", self.bearer, body={"requests": [
                {"appendDimension": {"sheetId": tab["sheetId"], "dimension": "ROWS", "length": short + 1000}}]})
            if status != 200:
                return status
        blocks = []
        for position in sorted(self.changed):
            if blocks and position == blocks[-1][0] + len(blocks[-1][1]):
                blocks[-1][1].append(self.changed[position])
            else:
                blocks.append((position, [self.changed[position]]))
        status, _ = self.http(self.base + "/values:batchUpdate", self.bearer, body={
            "valueInputOption": "RAW",
            "data": [{"range": f"Data!A{first}:F{first + len(rows) - 1}", "values": rows}
                     for first, rows in blocks]})
        return status


def run(sheet, bearer, http=call, get=fetch):
    """Return True when nothing needs a person's attention."""
    status = sheet.load()
    if status != 200:
        report("google sheet read", status, outcome(status))
        return False
    good = True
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
                        sheet.add(game, key, kind, processed, days)
                    report(f"apple {app_key} {kind} {key}", status, result)
                    good &= result in ("updated", "current", "waiting") or kind == "history"
    status = sheet.save()
    report("google sheet write", status, outcome(status))
    return good and status == 200


def main():
    sheet_id = os.environ.get("NUMBERS_SHEET_ID", "").strip() or manual_input("sheet_id")
    if not sheet_id:
        report("google sheet", 0, "needs_id")
        print("::warning::Add the NUMBERS_SHEET_ID secret so the daily run knows where to write.")
        return
    try:
        bearer = apple_token()
    except Exception:
        raise SystemExit("Apple authentication configuration unavailable") from None
    if not run(Sheet(sheet_id, os.environ["GOOGLE_ACCESS_TOKEN"]), bearer):
        raise SystemExit("Some App Store numbers could not be updated; see the outcomes above")


if __name__ == "__main__":
    main()
