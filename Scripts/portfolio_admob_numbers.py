#!/usr/bin/env python3
"""Copy AdMob's daily ad revenue into the owner's private Google Sheet.

This repository is public. Figures go only to the sheet. Logs carry a check
name, an HTTP status and a fixed outcome word (see portfolio_numbers_access).
AdMob does not accept service accounts, so this uses the owner's one-time
sign-in, which only needs the read-only scope admob.readonly.

Reference: developers.google.com/admob/api/reference/rest/v1/accounts.networkReport/generate
"""
import datetime as dt
import os
import re
import urllib.parse

from portfolio_numbers_access import ADMOB, APPS, PUBLISHER, admob_token, call, outcome, report
from portfolio_numbers_sheet import GAMES, Sheet, sheet_id

# Public App Store IDs, as AdMob stores them for linked iPhone apps.
APP_STORE_IDS = {"6814318676": "pack-one", "6804526553": "ez-trivia", "6835609349": "ultimate-ttt",
                 "6802886860": "gold-rush", "6843517985": "pop-legends", "6834231994": "star-run"}
PLATFORMS = {"IOS": "iPhone", "ANDROID": "Android"}
SOURCE = re.compile(r"AdMob daily read (\d{4}-\d{2}-\d{2})")
FIRST_DAYS, LATER_DAYS = 365, 35  # Google revises recent estimates.
MAX_ROWS = 100_000


class FormatChanged(Exception):
    """Google's answer does not look like its documentation."""


def version(source):
    found = SOURCE.fullmatch(source)
    return found and ("ads", (found[1],))


def open_sheet(where, bearer, http=call):
    return Sheet(where, bearer, "AdMob", version, http)


def plain(name):
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def list_apps(bearer, http):
    """{AdMob app ID: (game, platform)}. Other apps keep their AdMob name."""
    by_id = {bundle: GAMES[key] for key, bundle in APPS.items()}
    by_id.update({number: GAMES[key] for number, key in APP_STORE_IDS.items()})
    by_name = {plain(name): name for name in GAMES.values()}
    found, page = {}, ""
    while True:
        query = "?" + urllib.parse.urlencode({"pageSize": 1000, **({"pageToken": page} if page else {})})
        status, doc = http(f"{ADMOB}/accounts/{PUBLISHER}/apps{query}", bearer)
        if status != 200 or not isinstance(doc, dict):
            return status, None
        for app in doc.get("apps", []):
            linked, manual = app.get("linkedAppInfo") or {}, app.get("manualAppInfo") or {}
            name = str(manual.get("displayName") or linked.get("displayName") or "Unnamed app").strip()
            game = by_id.get(str(linked.get("appStoreId"))) or by_name.get(plain(name)) or name
            found[app.get("appId")] = (game, PLATFORMS.get(app.get("platform"), "other"))
        page = doc.get("nextPageToken")
        if not page:
            return status, found


def number(values, metric, kind):
    try:
        return float((values.get(metric) or {}).get(kind) or 0)
    except (TypeError, ValueError, AttributeError):
        raise FormatChanged from None


def parse(doc, apps, end):
    """{game: {date: {metric: total}}} from the report's list of messages."""
    if not isinstance(doc, list) or not any("header" in m for m in doc):
        raise FormatChanged
    games, first, count = {}, {}, 0
    for message in doc:
        row = message.get("row")
        if row is None:
            continue
        count += 1
        try:
            day = dt.datetime.strptime(row["dimensionValues"]["DATE"]["value"], "%Y%m%d").date()
            app = row["dimensionValues"]["APP"]
            game, platform = apps.get(app["value"]) or (app.get("displayLabel") or "Unnamed app", "other")
            values = row["metricValues"]
        except (KeyError, TypeError, ValueError):
            raise FormatChanged from None
        totals = games.setdefault(game, {}).setdefault(day.isoformat(), {})
        for metric, amount in ((f"Ad revenue (USD, {platform})",
                                number(values, "ESTIMATED_EARNINGS", "microsValue") / 1_000_000),
                               (f"Ad impressions ({platform})", number(values, "IMPRESSIONS", "integerValue")),
                               (f"Ad requests ({platform})", number(values, "AD_REQUESTS", "integerValue"))):
            totals[metric] = totals.get(metric, 0.0) + amount
            first[(game, metric)] = min(first.get((game, metric), day), day)
    if count >= MAX_ROWS:
        raise FormatChanged  # The answer may have been cut short.
    # AdMob leaves out days without activity. Those are real zeros.
    for (game, metric), day in first.items():
        while day <= end:
            games[game].setdefault(day.isoformat(), {}).setdefault(metric, 0.0)
            day += dt.timedelta(1)
    return games


def run(sheet, bearer, http=call, today=None):
    """Return True when nothing needs a person's attention."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    status = sheet.load()
    if status != 200:
        report("google sheet read", status, outcome(status))
        return False
    status, apps = list_apps(bearer, http)
    report("admob apps", status, "format" if apps is None and status == 200 else outcome(status))
    if apps is None:
        return False
    end = today - dt.timedelta(1)
    start = today - dt.timedelta(LATER_DAYS if sheet.seen else FIRST_DAYS)
    status, doc = http(f"{ADMOB}/accounts/{PUBLISHER}/networkReport:generate", bearer, body={"reportSpec": {
        "dateRange": {name: {"year": d.year, "month": d.month, "day": d.day}
                      for name, d in (("startDate", start), ("endDate", end))},
        "dimensions": ["DATE", "APP"], "metrics": ["ESTIMATED_EARNINGS", "IMPRESSIONS", "AD_REQUESTS"],
        "localizationSettings": {"currencyCode": "USD"}, "maxReportRows": MAX_ROWS}})
    if status != 200:
        report("admob report", status, outcome(status))
        return False
    try:
        games = parse(doc, apps, end)
    except FormatChanged:
        report("admob report", status, "format")
        return False
    for game, days in games.items():
        sheet.add(game, days, f"AdMob daily read {today.isoformat()}")
    report("admob report", status, "updated" if games else "empty")
    status = sheet.save()
    report("google sheet write", status, outcome(status))
    return status == 200


def main():
    where = sheet_id()
    if not where:
        return
    raw = os.environ.get("ADMOB_OAUTH_CREDENTIALS_JSON", "")
    bearer, result = admob_token(raw)
    if not raw.strip():
        print("::warning::Add the ADMOB_OAUTH_CREDENTIALS_JSON secret to start reading ad revenue.")
        return
    if not bearer or not run(open_sheet(where, os.environ["GOOGLE_ACCESS_TOKEN"]), bearer):
        raise SystemExit("AdMob numbers could not be updated; see the outcomes above")


if __name__ == "__main__":
    main()
