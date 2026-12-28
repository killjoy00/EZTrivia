#!/usr/bin/env python3
"""Copy Google Play's report files into the owner's private Google Sheet.

This repository is public. Figures go only to the sheet. Logs carry a check
name, an HTTP status and a fixed outcome word (see portfolio_numbers_access).
Sales files list individual orders. They are totalled in memory and nothing
about an order or buyer is kept.

Google's files (support.google.com/googleplay/android-developer/answer/6135870):
- One file per game and month, rewritten as days are added, so a newer copy
  replaces that month's figures. Nothing is added up across copies.
- Columns have changed over the years, so they are found by name.
- Text is UTF-16 in the statistics files and UTF-8 in the sales files.
"""
import csv
import io
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from portfolio_numbers_access import APPS, call, outcome, report
from portfolio_numbers_sheet import GAMES, Sheet, sheet_id

STORAGE = "https://storage.googleapis.com/storage/v1/b/"
BUCKET_SETTING = "Google Play reports bucket"
SOURCE = re.compile(r"Play (\w+) (\d{6}) updated (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)")
MONTH = re.compile(r"_(\d{4}(?:0[1-9]|1[0-2]))(?:_(\w+))?\.(?:csv|zip)")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
CURRENCY = re.compile(r"[A-Z]{3}")
MAX_BYTES = 100_000_000


class FormatChanged(Exception):
    """Google's file does not look like its documentation."""


def version(source):
    found = SOURCE.fullmatch(source)
    return found and ((found[1], found[2]), (found[3],))


def open_sheet(where, bearer, http=call):
    return Sheet(where, bearer, "Google Play", version, http)


def table(raw, needed):
    """Rows as {lower-case column: text}, after checking the needed columns."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16")
    elif b"\0" in raw[:100]:
        text = raw.decode("utf-16-le")
    else:
        text = raw.decode("utf-8-sig")
    lines = csv.reader(io.StringIO(text, newline=""))
    names = [n.strip().casefold() for n in next(lines, [])]
    if not needed <= set(names):
        raise FormatChanged
    for values in lines:
        if not any(values):
            continue
        if len(values) != len(names):
            raise FormatChanged
        yield {n: v.strip() for n, v in zip(names, values)}


def number(text):
    try:
        return float(text.replace(",", "") or 0)
    except ValueError:
        raise FormatChanged from None


def day_of(text):
    if not DAY.fullmatch(text):
        raise FormatChanged
    return text


def statistics(raw, package, columns):
    """Add up a statistics file by day. columns: {metric: accepted names}."""
    days, metrics = {}, None
    for row in table(raw, {"date", "package name"}):
        if metrics is None:
            metrics = {m: next((n for n in names if n in row), None) for m, names in columns.items()}
            if None in metrics.values():
                raise FormatChanged
        if row["package name"] != package:
            continue
        totals = days.setdefault(day_of(row["date"]), dict.fromkeys(columns, 0.0))
        for metric, name in metrics.items():
            totals[metric] += number(row[name])
    return days


def installs(raw, package):
    return statistics(raw, package, {
        "Downloads": ("daily user installs",), "Device installs": ("daily device installs",),
        "Uninstalls": ("daily user uninstalls",),
        "Active devices": ("active device installs", "installs on active devices")})


def listing(raw, package):
    return statistics(raw, package, {
        "Store page views": ("store listing visitors",),
        "Downloads from store page": ("store listing acquisitions",)})


def sources(raw, package):
    """Store page figures split by traffic source, under Google's own labels.

    Google moves small sources into "Other", so labels are kept as written
    rather than matched against a list that could silently read as zero.
    """
    days, labels = {}, set()
    for row in table(raw, {"date", "package name", "traffic source",
                           "store listing visitors", "store listing acquisitions"}):
        if row["package name"] != package:
            continue
        label = row["traffic source"] or "not given"
        labels.add(label)
        totals = days.setdefault(day_of(row["date"]), {})
        for metric, name in (("Store page views", "store listing visitors"),
                             ("Downloads from store page", "store listing acquisitions")):
            metric = f"{metric} ({label})"
            totals[metric] = totals.get(metric, 0.0) + number(row[name])
    # Zeros replace an older copy's figure when a source is absent that day.
    for totals in days.values():
        for label in labels:
            totals.setdefault(f"Store page views ({label})", 0.0)
            totals.setdefault(f"Downloads from store page ({label})", 0.0)
    return days


def sales(raw, month):
    """{package: {date: {"Revenue (USD)": total}}} for one month of orders.

    Buyers pay in their own currency. Google gives no exchange rate here, so
    each currency keeps its own metric and nothing is converted.
    """
    with zipfile.ZipFile(io.BytesIO(raw)) as packed:
        names = [n for n in packed.namelist() if n.casefold().endswith(".csv")]
        if not names or sum(packed.getinfo(n).file_size for n in names) > MAX_BYTES:
            raise FormatChanged
        files = [packed.read(n) for n in names]
    games = {}
    for data in files:
        for row in table(data, {"order charged date", "product id", "currency of sale", "charged amount"}):
            day, currency = day_of(row["order charged date"]), row["currency of sale"].upper()
            if not CURRENCY.fullmatch(currency):
                raise FormatChanged
            totals = games.setdefault(row["product id"], {}).setdefault(day, {"Revenue (USD)": 0.0})
            metric = f"Revenue ({currency})"
            # Refunds are separate rows with a negative charged amount.
            totals[metric] = totals.get(metric, 0.0) + number(row["charged amount"])
    return games


# key: (folder and file start, file endings in order of preference, reader)
REPORTS = {"installs": ("stats/installs/installs_", ("overview", "country"), installs),
           "listing": ("stats/store_performance/store_performance_", ("country",), listing),
           "sources": ("stats/store_performance/store_performance_", ("traffic_source",), sources)}


class Bucket:
    def __init__(self, name, bearer, http=call, get=None):
        name = name.removeprefix("gs://").strip("/").split("/")[0]
        self.base = STORAGE + urllib.parse.quote(name, safe="") + "/o"
        self.bearer, self.http, self.get = bearer, http, get or self.download

    def list(self, prefix):
        """Every file under a prefix: (status, [(name, updated)])."""
        found, page = [], ""
        while True:
            query = {"prefix": prefix, "fields": "items(name,updated),nextPageToken", "maxResults": 1000}
            if page:
                query["pageToken"] = page
            status, doc = self.http(self.base + "?" + urllib.parse.urlencode(query), self.bearer)
            if status != 200 or not isinstance(doc, dict):
                return status if status != 200 else 0, []
            found += [(i["name"], i["updated"]) for i in doc.get("items", [])]
            page = doc.get("nextPageToken")
            if not page:
                return status, found

    def download(self, name):
        request = urllib.request.Request(self.base + "/" + urllib.parse.quote(name, safe="") + "?alt=media",
                                         headers={"Authorization": "Bearer " + self.bearer})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read(MAX_BYTES + 1)
                return (response.status, raw) if len(raw) <= MAX_BYTES else (0, b"")
        except urllib.error.HTTPError as exc:
            return exc.code, b""
        except OSError:
            return 0, b""


def months(files, prefix, endings):
    """The best file for each month: {yyyymm: (name, updated)}."""
    best = {}
    for name, updated in files:
        found = MONTH.fullmatch(name[len(prefix) - 1:]) if name.startswith(prefix) else None
        if found and (found[2] or "") in endings:
            rank = endings.index(found[2] or "")
            if found[1] not in best or rank < best[found[1]][0]:
                best[found[1]] = (rank, name, updated)
    return {month: best[month][1:] for month in sorted(best)}


def copy(sheet, bucket, key, games, files, read):
    """Read each new monthly file and queue it. `read` gives {game: days}."""
    result, status = "current" if files else "empty", 200
    for month, (name, updated) in files.items():
        # Skip a month once the sheet already holds this copy or a newer one.
        if any((updated,) <= sheet.seen.get((game, (key, month)), ("",)) for game in games):
            continue
        status, raw = bucket.get(name)
        if status != 200:
            return status, outcome(status)
        try:
            for game, days in read(raw, month).items():
                sheet.add(game, days, f"Play {key} {month} updated {updated}")
        except (FormatChanged, UnicodeDecodeError, csv.Error, zipfile.BadZipFile, ValueError):
            return status, "format"
        result = "updated"
    return status, result


def run(sheet, bearer, http=call, get=None):
    """Return True when nothing needs a person's attention."""
    status, name = sheet.setting(BUCKET_SETTING)
    if status == 200 and not name:
        report("play reports", 0, "needs_id")
        return False
    if status == 200:
        status = sheet.load()
    if status != 200:
        report("google sheet read", status, outcome(status))
        return False
    bucket, good = Bucket(name, bearer, http, get), True
    for app_key, package in APPS.items():
        game = GAMES[app_key]
        for key, (start, endings, reader) in REPORTS.items():
            prefix = f"{start}{package}_"
            status, files = bucket.list(prefix)
            result = outcome(status)
            if status == 200:
                status, result = copy(sheet, bucket, key, [game], months(files, prefix, endings),
                                      lambda raw, _: {game: reader(raw, package)})
            report(f"play {app_key} {key}", status, result)
            good &= result in ("updated", "current", "empty")
    prefix, names = "sales/salesreport_", {package: GAMES[k] for k, package in APPS.items()}
    status, files = bucket.list(prefix)
    result = outcome(status)
    if status == 200:
        status, result = copy(sheet, bucket, "sales", list(names.values()), months(files, prefix, ("",)),
                              lambda raw, month: {names[p]: days for p, days in sales(raw, month).items()
                                                  if p in names})
    report("play sales", status, result)
    good &= result in ("updated", "current", "empty")
    status = sheet.save()
    report("google sheet write", status, outcome(status))
    return good and status == 200


def main():
    where = sheet_id()
    if where and not run(open_sheet(where, os.environ["GOOGLE_ACCESS_TOKEN"]), os.environ["GOOGLE_ACCESS_TOKEN"]):
        raise SystemExit("Some Google Play numbers could not be updated; see the outcomes above")


if __name__ == "__main__":
    main()
