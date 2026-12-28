"""The owner's private numbers sheet, shared by the App Store and Play jobs."""
import datetime as dt
import os
import urllib.parse

from portfolio_numbers_access import call, manual_input, report

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"
GAMES = {"pack-one": "Pack One", "ez-trivia": "EZ Trivia", "ultimate-ttt": "Ultimate Tic/Tac/Toe",
         "gold-rush": "Gold Rush", "pop-legends": "Pop Legends", "star-run": "Star/Run"}
EPOCH = dt.date(1899, 12, 30)  # Day zero of Google Sheets date numbers.


def sheet_id():
    """The private sheet, from the secret or a manual run. Never printed."""
    found = os.environ.get("NUMBERS_SHEET_ID", "").strip() or manual_input("sheet_id")
    if not found:
        report("google sheet", 0, "needs_id")
        print("::warning::Add the NUMBERS_SHEET_ID secret so the daily run knows where to write.")
    return found


class Sheet:
    """The Data tab: Date, Store, Game, Metric, Value, Source report.

    `version` reads a Source report cell and returns (what it covers, how new
    it is), or None for text it did not write. Newer figures replace older ones
    for the same day, and rows from other stores are never touched.
    """

    def __init__(self, where, bearer, store, version, http=call):
        self.base = SHEETS + urllib.parse.quote(where, safe="")
        self.bearer, self.store, self.version, self.http = bearer, store, version, http
        self.rows, self.next_row, self.seen, self.changed = {}, 2, {}, {}

    def read(self, cells):
        status, doc = self.http(self.base + "/values/" + urllib.parse.quote(cells, safe="")
                                + "?valueRenderOption=UNFORMATTED_VALUE&dateTimeRenderOption=SERIAL_NUMBER",
                                self.bearer)
        if status != 200:
            return status, []
        # A real answer always names its range, even for an empty tab. Without
        # it the reply was cut short, and writing would overwrite old rows.
        if not isinstance(doc, dict) or "range" not in doc:
            return 0, []
        return status, doc.get("values", [])

    def setting(self, name):
        """A value from the private Settings tab, or an empty string."""
        status, values = self.read("Settings!A2:B50")
        return status, next((str(r[1]).strip() for r in values if len(r) > 1 and r[0] == name), "")

    def load(self):
        status, values = self.read("Data!A2:F")
        if status != 200:
            return status
        self.next_row = len(values) + 2
        for position, row in enumerate(values, 2):
            if len(row) < 6 or row[1] != self.store or not isinstance(row[0], (int, float)):
                continue
            found = self.version(str(row[5]))
            if not found:
                continue
            covers, age = found
            self.rows[(int(row[0]), row[2], row[3])] = (position, age)
            mark = (row[2], covers)
            self.seen[mark] = max(self.seen.get(mark, age), age)
        return status

    def add(self, game, days, source):
        """Queue {date: {metric: value}} unless the sheet has a newer version."""
        _, age = self.version(source)
        for day, totals in days.items():
            serial = (dt.date.fromisoformat(day) - EPOCH).days
            for metric, value in totals.items():
                where = (serial, game, metric)
                position, had = self.rows.get(where, (None, None))
                if had is not None and age < had:
                    continue
                if position is None:
                    position, self.next_row = self.next_row, self.next_row + 1
                self.rows[where] = (position, age)
                self.changed[position] = [serial, self.store, game, metric, round(value, 2), source]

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
