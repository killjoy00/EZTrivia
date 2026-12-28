"""Apple's daily Sales and Trends files: downloads and estimated proceeds.

These are ready the next morning and reach back a year, so they fill the gap
before the richer analytics reports start. Metrics are labelled "(sales
report)" because the two sources count slightly differently and must never be
added together or replace each other.

Reference: developer.apple.com/help/app-store-connect/reference/reporting/summary-sales-report
"""
import concurrent.futures
import csv
import datetime as dt
import gzip
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from portfolio_numbers_access import APPLE, APPS, call, outcome, report
from portfolio_numbers_sheet import GAMES

VENDOR_SETTING = "Apple vendor number"
VENDOR = re.compile(r"\d{5,12}")
CURRENCY = re.compile(r"[A-Z]{3}")
NEEDED = {"sku", "product type identifier", "units", "developer proceeds", "begin date",
          "currency of proceeds", "apple identifier", "parent identifier"}
COVERS = ("sales", "daily")
KEEP_DAYS = 364  # Apple keeps daily files for about a year.
MAX_BYTES = 50_000_000


class FormatChanged(Exception):
    """Apple's file does not look like its documentation."""


def fetch(url, bearer):
    """(status, bytes), keeping the body of a refusal so it can be understood."""
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + bearer, "Accept": "application/a-gzip, application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read(MAX_BYTES)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(200_000)
    except OSError:
        return 0, b""


def no_sales(status, raw):
    """Apple answers 404 both for a day without sales and for a day it has not
    published yet. Only the message tells them apart."""
    if status != 404:
        return False
    try:
        details = [str(e.get("detail", "")) for e in json.loads(raw)["errors"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return any(d.casefold().startswith("there were no sales") for d in details)


def number(text):
    try:
        return float(text or 0)
    except ValueError:
        raise FormatChanged from None


def metric_for(kind):
    """Which count a product type belongs to, or None for ones not counted."""
    if kind in ("1", "1F", "1T", "F1"):
        return "Downloads (sales report)"
    if kind in ("3", "3F", "3T", "F3"):
        return "Redownloads (sales report)"
    if kind in ("7", "7F", "7T", "F7"):
        return "Updates (sales report)"
    if kind.startswith(("IA", "FI")) and kind != "IA3":  # IA3 is a free restore.
        return "In-app purchases (sales report)"
    return None


def parse(raw, day, owners):
    """{game: {metric: total}} for one day. owners: {app ID or SKU: game}."""
    if raw[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as packed:
            raw = packed.read(MAX_BYTES)
    lines = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t",
                       quoting=csv.QUOTE_NONE)
    names = [n.strip().casefold() for n in next(lines, [])]
    if not NEEDED <= set(names):
        raise FormatChanged
    games = {}
    for values in lines:
        if not any(values):
            continue
        if len(values) != len(names):
            raise FormatChanged
        row = {n: v.strip() for n, v in zip(names, values)}
        if row["begin date"] != dt.date.fromisoformat(day).strftime("%m/%d/%Y"):
            raise FormatChanged
        # A purchase inside an app names the app's SKU as its parent.
        game = owners.get(row["parent identifier"]) or owners.get(row["apple identifier"])
        if not game:
            continue
        totals = games.setdefault(game, {"Downloads (sales report)": 0.0})
        units, metric = number(row["units"]), metric_for(row["product type identifier"].upper())
        if metric:
            totals[metric] = totals.get(metric, 0.0) + units
        # Proceeds are per unit, in the currency Apple pays; refunds have negative units.
        earned = units * number(row["developer proceeds"])
        if earned:
            currency = row["currency of proceeds"].upper()
            if not CURRENCY.fullmatch(currency):
                raise FormatChanged
            metric = f"Proceeds ({currency}, sales report)"
            totals[metric] = totals.get(metric, 0.0) + earned
    return games


def owners_of(bearer, http):
    """Map each game's App Store ID and SKU to its name."""
    status, doc = http(APPLE + "/apps?" + urllib.parse.urlencode(
        {"filter[bundleId]": ",".join(APPS.values()), "fields[apps]": "bundleId,sku", "limit": 50}), bearer)
    names, owners = {bundle: GAMES[key] for key, bundle in APPS.items()}, {}
    for row in (doc or {}).get("data", []) if status == 200 else []:
        info = row.get("attributes", {})
        if info.get("bundleId") in names:
            owners[str(row["id"])] = names[info["bundleId"]]
            if info.get("sku"):
                owners[str(info["sku"])] = names[info["bundleId"]]
    return status, owners if set(owners.values()) == set(names.values()) else None


def copy(sheet, vendor, bearer, http=call, get=fetch, today=None):
    """Queue every missing day, oldest first. Return (outcome, status).

    It stops at the first day it cannot read, so the newest day in the sheet
    always marks how far it got, and the next run carries on from there.
    """
    status, owners = owners_of(bearer, http)
    if not owners:
        return "error" if status == 200 else outcome(status), status
    today = today or dt.datetime.now(dt.timezone.utc).date()
    released = {game for game in GAMES.values() if (game, COVERS) in sheet.seen}
    done = max((sheet.seen[(game, COVERS)][0] for game in released), default=None)
    day = dt.date.fromisoformat(done) + dt.timedelta(1) if done else today
    day = max(day, today - dt.timedelta(KEEP_DAYS)) if done else today - dt.timedelta(KEEP_DAYS)
    wanted = [(day + dt.timedelta(n)).isoformat() for n in range((today - day).days)]
    result, status = "current", 200

    def read(day):
        return get(APPLE + "/salesReports?" + urllib.parse.urlencode({
            "filter[frequency]": "DAILY", "filter[reportType]": "SALES", "filter[reportSubType]": "SUMMARY",
            "filter[reportDate]": day, "filter[vendorNumber]": vendor}), bearer)

    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for start in range(0, len(wanted), 30):
            batch = wanted[start:start + 30]
            for day, (status, raw) in zip(batch, pool.map(read, batch)):
                games = {}
                if status == 200:
                    try:
                        games = parse(raw, day, owners)
                    except (FormatChanged, UnicodeDecodeError, OSError, EOFError, csv.Error):
                        return "format", status
                elif not no_sales(status, raw):
                    # The last two days may simply not be published yet.
                    late = status == 404 and day >= (today - dt.timedelta(2)).isoformat()
                    return (result if result == "updated" else "waiting") if late else outcome(status), status
                released |= set(games)
                for game in released:
                    # A released game missing from the file had a real zero.
                    totals = games.get(game, {"Downloads (sales report)": 0.0})
                    sheet.add(game, {day: totals}, f"Apple sales daily {day}")
                    result = "updated"
    return result if released or not wanted else "empty", status


def run(sheet, bearer, http=call, get=fetch, today=None):
    """Return True when nothing needs a person's attention."""
    status, vendor = sheet.setting(VENDOR_SETTING)
    if status != 200:
        report("apple sales", status, outcome(status))
        return False
    if not vendor:
        report("apple sales", 0, "needs_id")
        return True  # Optional until the owner adds it.
    if not VENDOR.fullmatch(vendor):
        report("apple sales", 0, "format")
        return False
    result, status = copy(sheet, vendor, bearer, http, get, today)
    report("apple sales", status, result)
    return result in ("updated", "current", "waiting", "empty")
