#!/usr/bin/env python3
"""Owner-approved App Store Connect steps for Ultimate Tic Tac Toe 1.1.

The request file names one stage:
  status       read only
  screenshots  capture and compose only (done by the workflow, no Apple access)
  draft        create or update the 1.1 draft: listing, notes, images, build, Remove Ads text
  submit       send the prepared draft to App Review
  price        set Remove Ads to US $2.99, once 1.1 is live
Every write is read back. A stage can be run again safely.
"""
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import urllib.request

import ultttt_listing_v11 as listing_tool
from ultttt_listing_v11 import APP, BUNDLE, EDITABLE, VERSION, attrs, one, require, state

SKU = "com.killjoy00.ultttt.remove_ads"
PRICE = "2.99"
IAP_DESCRIPTION = "Remove all ads forever with a one-time purchase."
REQUEST = Path(".github/ultttt-release-v11-request.json")
STAGES = ("status", "screenshots", "draft", "submit", "price")
SETS = {"iphone": "APP_IPHONE_67", "ipad": "APP_IPAD_PRO_3GEN_129"}
# The owner left the tutorial picture out here: half empty on iPad, US wording in the UK.
LEFT_OUT = {(locale, device): {"tutorial"} for locale, device in
            (("en-US", "ipad"), ("en-GB", "iphone"), ("en-GB", "ipad"))}
BUSY = {"WAITING_FOR_REVIEW", "IN_REVIEW", "UNRESOLVED_ISSUES", "CANCELING", "COMPLETING"}
IAP_DRAFT = {"PREPARE_FOR_SUBMISSION", "READY_FOR_REVIEW", "REJECTED", "DEVELOPER_REJECTED"}
LIVE = {"READY_FOR_SALE", "READY_FOR_DISTRIBUTION"}
SAMPLE_WAIT = 5


def link(kind, ident):
    return {"data": {"type": kind, "id": ident}}


def check_request(r):
    require(r.get("repository") == "killjoy00/Ultttt" and r.get("bundleID") == BUNDLE, "Wrong app")
    require(r.get("version") == VERSION and r.get("stage") in STAGES, "Wrong version or stage")
    require(re.fullmatch(r"[a-f0-9]{40}", r.get("sha", "")), "Missing immutable source")
    require(r.get("ownerApproved") is True, "The owner has not approved this")
    if r["stage"] in ("draft", "submit"):
        require(re.fullmatch(r"\d{6}", r.get("build", "")), "Name the exact build")
        require(re.fullmatch(r"\d+", r.get("screenshotsRun", "")), "Name the reviewed screenshot run")


def newest_live(rows):
    """Apple keeps every released version READY_FOR_SALE; the highest number is the live one."""
    released = [v for v in rows if state(v) in LIVE]
    require(released, "No released version")
    return max(released, key=lambda v: [int(n) for n in attrs(v)["versionString"].split(".")])


class Store:
    def __init__(self, apple, put=None, version=VERSION):
        self.apple, self.put, self.version = apple, put or put_bytes, version

    def get(self, path, **params):
        return self.apple("GET", path, params=params or None)["data"]

    def write(self, method, path, kind, attributes=None, ident=None, **relations):
        data = {"type": kind}
        if ident:
            data["id"] = ident
        if attributes:
            data["attributes"] = attributes
        if relations:
            data["relationships"] = relations
        return self.apple(method, path, {"data": data})["data"]

    def change(self, kind, ident, values, api="v1"):
        path = f"/{api}/{kind}/{ident}"
        if any(attrs(self.get(path)).get(k) != v for k, v in values.items()):
            self.write("PATCH", path, kind, values, ident)
        saved = attrs(self.get(path))
        require(all(saved.get(k) == v for k, v in values.items()), f"Apple did not save {sorted(values)}")

    def versions(self):
        app = self.get(f"/v1/apps/{APP}")
        require(attrs(app).get("bundleId") == BUNDLE, "Wrong Apple app")
        rows = [v for v in self.get(f"/v1/apps/{APP}/appStoreVersions", limit=50) if attrs(v).get("platform") == "IOS"]
        print("Versions:", [(attrs(v)["versionString"], state(v)) for v in rows], flush=True)
        return rows

    def draft(self):
        return one(self.versions(), lambda v: attrs(v)["versionString"] == self.version and state(v) in EDITABLE,
                   f"editable iOS {self.version} draft")

    def product(self):
        return one(self.get(f"/v1/apps/{APP}/inAppPurchasesV2", limit=50),
                   lambda p: attrs(p).get("productId") == SKU, "Remove Ads purchase")

    def build(self, number):
        rows = [b for b in self.get("/v1/builds", **{"filter[app]": APP, "filter[version]": number, "limit": 20})
                if attrs(self.get(f"/v1/builds/{b['id']}/preReleaseVersion")).get("version") == self.version]
        require(len(rows) == 1 and attrs(rows[0]).get("processingState") == "VALID" and not attrs(rows[0]).get("expired"),
                "The build is not ready")
        return rows[0]

    def prices(self, product):
        sid = self.get(f"/v2/inAppPurchases/{product}/iapPriceSchedule")["id"]
        page = self.apple("GET", f"/v1/inAppPurchasePriceSchedules/{sid}/manualPrices",
                          params={"include": "inAppPurchasePricePoint,territory", "limit": 50})
        points = {p["id"]: str(attrs(p).get("customerPrice")) for p in page.get("included", [])
                  if p["type"] == "inAppPurchasePricePoints"}
        found = []
        for row in page["data"]:
            rel = row.get("relationships", {})
            found.append(((rel.get("territory", {}).get("data") or {}).get("id"),
                          points.get((rel.get("inAppPurchasePricePoint", {}).get("data") or {}).get("id")),
                          attrs(row).get("startDate"), attrs(row).get("endDate")))
        return found


def put_bytes(operation, blob):
    piece = blob[operation["offset"]:operation["offset"] + operation["length"]]
    headers = {h["name"]: h["value"] for h in operation.get("requestHeaders", [])}
    for attempt in range(3):
        try:
            request = urllib.request.Request(operation["url"], data=piece, headers=headers, method=operation["method"])
            with urllib.request.urlopen(request, timeout=120):
                return
        except OSError:
            # The upload address is temporary and private, so it is never printed.
            if attempt == 2:
                raise SystemExit("Screenshot upload failed") from None
            time.sleep(3 * (attempt + 1))


def show_status(store, request):
    rows = store.versions()
    for version in rows[:2]:
        for text in store.get(f"/v1/appStoreVersions/{version['id']}/appStoreVersionLocalizations", limit=50):
            print(attrs(version)["versionString"], attrs(text)["locale"], json.dumps(attrs(text).get("keywords")))
            for group in store.get(f"/v1/appStoreVersionLocalizations/{text['id']}/appScreenshotSets", limit=50):
                shots = store.get(f"/v1/appScreenshotSets/{group['id']}/appScreenshots", limit=50)
                print("  ", attrs(group)["screenshotDisplayType"], [attrs(s).get("fileName") for s in shots])
    product = store.product()
    print("Remove Ads:", attrs(product).get("state"), "prices", store.prices(product["id"]))
    for version in store.get(f"/v2/inAppPurchases/{product['id']}/versions", limit=20):
        print("  purchase version", attrs(version))
    builds = store.get("/v1/builds", **{"filter[app]": APP, "sort": "-uploadedDate", "limit": 5})
    print("Builds:", [(attrs(b).get("version"), attrs(b).get("processingState")) for b in builds])
    print("Submissions:", [attrs(s).get("state") for s in
                           store.get(f"/v1/apps/{APP}/reviewSubmissions", **{"filter[platform]": "IOS", "limit": 10})])


def upload_screenshot(store, group, file, checksum):
    blob = file.read_bytes()
    shot = store.write("POST", "/v1/appScreenshots", "appScreenshots", {"fileName": file.name, "fileSize": len(blob)},
                       appScreenshotSet=link("appScreenshotSets", group["id"]))
    for operation in attrs(shot)["uploadOperations"]:
        store.put(operation, blob)
    store.write("PATCH", f"/v1/appScreenshots/{shot['id']}", "appScreenshots",
                {"uploaded": True, "sourceFileChecksum": checksum}, shot["id"])


def order_screenshots(store, group, order):
    path = f"/v1/appScreenshotSets/{group['id']}/appScreenshots"
    if [s["id"] for s in store.get(path, limit=50)] != order:
        store.apple("PATCH", f"/v1/appScreenshotSets/{group['id']}/relationships/appScreenshots",
                    {"data": [{"type": "appScreenshots", "id": i} for i in order]})
    require([s["id"] for s in store.get(path, limit=50)] == order, "Screenshot order was not saved")


def set_screenshots(store, text, device, files):
    base = f"/v1/appStoreVersionLocalizations/{text['id']}/appScreenshotSets"
    group = next((g for g in store.get(base, limit=50) if attrs(g)["screenshotDisplayType"] == SETS[device]), None)
    if group is None:
        group = store.write("POST", "/v1/appScreenshotSets", "appScreenshotSets",
                            {"screenshotDisplayType": SETS[device]},
                            appStoreVersionLocalization=link("appStoreVersionLocalizations", text["id"]))
    path = f"/v1/appScreenshotSets/{group['id']}/appScreenshots"
    sums = {f.name: hashlib.md5(f.read_bytes()).hexdigest() for f in files}

    def current(shot):
        return attrs(shot).get("sourceFileChecksum") == sums.get(attrs(shot).get("fileName"), "none")

    old = store.get(path, limit=50)
    have = {attrs(s)["fileName"] for s in old if current(s)}
    require(len(old) + len(set(sums) - have) <= 10, "Apple allows ten screenshots in a set")
    for file in files:
        if file.name not in have:
            upload_screenshot(store, group, file, sums[file.name])
    for _ in range(36):
        shots = store.get(path, limit=50)
        ready = {attrs(s)["fileName"]: s["id"] for s in shots if current(s)
                 and (attrs(s).get("assetDeliveryState") or {}).get("state") == "COMPLETE"}
        if set(ready) == set(sums):
            break
        time.sleep(SAMPLE_WAIT)
    require(set(ready) == set(sums), "Apple has not finished processing the screenshots")
    # The draft's copies of the old images go only once every new one is ready.
    # Images on the live version belong to that version and are not touched.
    for shot in shots:
        if shot["id"] not in ready.values():
            print("Removing from the 1.1 draft:", attrs(shot).get("fileName"), flush=True)
            store.apple("DELETE", f"/v1/appScreenshots/{shot['id']}")
    order_screenshots(store, group, [ready[f.name] for f in files])
    print("VERIFIED screenshots", attrs(text)["locale"], SETS[device], len(files), flush=True)


def check_links(store, version):
    """Apple adds an empty text entry for a new language, so copy the US links into it."""
    base = f"/v1/appStoreVersions/{version['id']}/appStoreVersionLocalizations"
    source = attrs(one(store.get(base, limit=50), lambda t: attrs(t)["locale"] == "en-US", "en-US text"))
    links = {k: source[k] for k in ("supportUrl", "marketingUrl") if source.get(k)}
    require("supportUrl" in links, "The en-US text has no support link")
    for text in store.get(base, limit=50):
        missing = {k: v for k, v in links.items() if not attrs(text).get(k)}
        if missing:
            store.change("appStoreVersionLocalizations", text["id"], missing)
    info = one(store.get(f"/v1/apps/{APP}/appInfos", limit=50), lambda i: state(i) in EDITABLE, "editable app information")
    names = store.get(f"/v1/appInfos/{info['id']}/appInfoLocalizations", limit=50)
    require({attrs(n)["locale"] for n in names} >= set(listing_tool.LOCALES), "A language is missing")
    require(all(attrs(n).get("privacyPolicyUrl") for n in names), "A language has no privacy policy link")
    print("VERIFIED support and privacy links", sorted(attrs(n)["locale"] for n in names), links, flush=True)


def purchase_draft(store, product):
    base = f"/v2/inAppPurchases/{product['id']}/versions"
    return next((v for v in store.get(base, limit=20) if attrs(v).get("state") in IAP_DRAFT), None)


def attach_build(store, vid, build):
    where = f"/v1/appStoreVersions/{vid}/relationships/build"
    if (store.get(where) or {}).get("id") != build["id"]:
        store.apple("PATCH", where, link("builds", build["id"]))
    require((store.get(where) or {}).get("id") == build["id"], "The build was not attached")
    print("VERIFIED build", attrs(build)["version"], flush=True)


def keep_game_center(store, live, vid):
    """Game Center must stay on for the new version, as it is on the live one."""
    def game_center(ident):
        try:
            return store.get(f"/v1/appStoreVersions/{ident}/gameCenterAppVersion")
        except SystemExit as error:
            if "HTTP 404" in str(error):
                return None
            raise
    if attrs(game_center(live) or {}).get("enabled"):
        center = game_center(vid) or store.write("POST", "/v1/gameCenterAppVersions", "gameCenterAppVersions",
                                                 appStoreVersion=link("appStoreVersions", vid))
        store.change("gameCenterAppVersions", center["id"], {"enabled": True})
        print("VERIFIED Game Center on", flush=True)
    else:
        print("::warning::Game Center does not read as enabled on the live version; check it before submitting")


def make_draft(store, request, listing, images):
    listing_tool.check_listing(listing)
    files = {(locale, device): [Path(images, locale, device, f"ultttt-11-{i:02d}-{item['scene']}.png")
                                for i, item in enumerate(listing["screenshots"], 1)
                                if item["scene"] not in LEFT_OUT.get((locale, device), ())]
             for locale in listing_tool.LOCALES for device in SETS}
    require(all(f.is_file() for group in files.values() for f in group), "Missing screenshots")
    build = store.build(request["build"])
    rows = store.versions()
    live = newest_live(rows)
    if not any(attrs(v)["versionString"] == VERSION for v in rows):
        store.write("POST", "/v1/appStoreVersions", "appStoreVersions",
                    {"platform": "IOS", "versionString": VERSION, "releaseType": "AFTER_APPROVAL"},
                    app=link("apps", APP))
        print("Created the 1.1 draft", flush=True)
    version = store.draft()
    vid = version["id"]
    store.change("appStoreVersions", vid, {"releaseType": "AFTER_APPROVAL"})
    listing_tool.apply(store.apple, listing)
    texts = store.get(f"/v1/appStoreVersions/{vid}/appStoreVersionLocalizations", limit=50)
    for locale in listing_tool.LOCALES:
        text = one(texts, lambda t: attrs(t)["locale"] == locale, locale + " text")
        store.change("appStoreVersionLocalizations", text["id"], {"whatsNew": listing["whatsNew"]})
        for device in SETS:
            set_screenshots(store, text, device, files[locale, device])
    attach_build(store, vid, build)
    check_links(store, version)
    keep_game_center(store, live["id"], vid)

    product = store.product()
    sale = purchase_draft(store, product) or store.write(
        "POST", "/v1/inAppPurchaseVersions", "inAppPurchaseVersions",
        inAppPurchase=link("inAppPurchases", product["id"]))
    texts = store.get(f"/v1/inAppPurchaseVersions/{sale['id']}/localizations", limit=50)
    text = next((t for t in texts if attrs(t).get("locale") == "en-US"), None)
    if text is None:
        store.write("POST", "/v2/inAppPurchaseLocalizations", "inAppPurchaseLocalizations",
                    {"locale": "en-US", "name": "Remove Ads", "description": IAP_DESCRIPTION},
                    version=link("inAppPurchaseVersions", sale["id"]))
    else:
        store.change("inAppPurchaseLocalizations", text["id"], {"description": IAP_DESCRIPTION}, "v2")
    print("VERIFIED Remove Ads text. The 1.1 draft is ready; nothing was submitted.", flush=True)


def contents(store, submission):
    rows = store.get(f"/v1/reviewSubmissions/{submission}/items",
                     include="appStoreVersion,inAppPurchaseVersion", limit=50)
    refs = [next((r["data"] for r in row.get("relationships", {}).values() if r.get("data")), None) for row in rows]
    return {(r["type"], r["id"]) if r else ("other", row["id"]) for r, row in zip(refs, rows)}


def ready_version(store, request):
    version = store.draft()
    build = store.build(request["build"])
    require((store.get(f"/v1/appStoreVersions/{version['id']}/relationships/build") or {}).get("id") == build["id"],
            "The approved build is not attached")
    check_links(store, version)
    return version


def submit(store, request):
    version = ready_version(store, request)
    sale = purchase_draft(store, store.product())
    require(sale, "The new Remove Ads text is not ready")
    send(store, {"appStoreVersion": ("appStoreVersions", version["id"]),
                 "inAppPurchaseVersion": ("inAppPurchaseVersions", sale["id"])})


def send(store, wanted):
    """Submit exactly the wanted items to App Review, or nothing."""
    rows = store.get(f"/v1/apps/{APP}/reviewSubmissions", **{"filter[platform]": "IOS", "limit": 50})
    require(not [r for r in rows if attrs(r).get("state") in BUSY], "Apple already has a submission")
    waiting = [r for r in rows if attrs(r).get("state") == "READY_FOR_REVIEW"]
    require(len(waiting) < 2, "More than one unsent submission")
    submission = waiting[0] if waiting else store.write("POST", "/v1/reviewSubmissions", "reviewSubmissions",
                                                        {"platform": "IOS"}, app=link("apps", APP))
    sid = submission["id"]
    require(not contents(store, sid) - set(wanted.values()), "The unsent submission has other items")
    for name, item in wanted.items():
        if item not in contents(store, sid):
            store.write("POST", "/v1/reviewSubmissionItems", "reviewSubmissionItems",
                        reviewSubmission=link("reviewSubmissions", sid), **{name: link(*item)})
    require(contents(store, sid) == set(wanted.values()), "The submission is not exactly what was approved; not sent")
    store.write("PATCH", f"/v1/reviewSubmissions/{sid}", "reviewSubmissions", {"submitted": True}, sid)
    for _ in range(12):
        now = attrs(store.get(f"/v1/reviewSubmissions/{sid}")).get("state")
        if now in ("WAITING_FOR_REVIEW", "IN_REVIEW"):
            print("VERIFIED submitted to App Review:", now, flush=True)
            return
        time.sleep(SAMPLE_WAIT)
    raise SystemExit("Apple has not confirmed the submission; check before trying again")


def set_price(store):
    live = newest_live(store.versions())
    require(attrs(live)["versionString"] == VERSION, "The price changes only once 1.1 is live")
    product = store.product()["id"]
    before = store.prices(product)
    print("Before:", before, flush=True)
    if [(t, p) for t, p, *_ in before] != [("USA", PRICE)]:
        # A new schedule replaces the old one, so refuse anything but the known price.
        require([(t, p) for t, p, *_ in before] == [("USA", "1.99")], "Unexpected existing prices; not replaced")
        point = one(store.get(f"/v2/inAppPurchases/{product}/pricePoints", **{"filter[territory]": "USA", "limit": 8000}),
                    lambda p: str(attrs(p).get("customerPrice")) == PRICE, "US $2.99 price point")
        temp = "${remove-ads-usa}"
        store.apple("POST", "/v1/inAppPurchasePriceSchedules", {
            "data": {"type": "inAppPurchasePriceSchedules", "relationships": {
                "inAppPurchase": link("inAppPurchases", product), "baseTerritory": link("territories", "USA"),
                "manualPrices": {"data": [{"type": "inAppPurchasePrices", "id": temp}]}}},
            "included": [{"type": "inAppPurchasePrices", "id": temp, "attributes": {"startDate": None},
                          "relationships": {"inAppPurchasePricePoint": link("inAppPurchasePricePoints", point["id"]),
                                            "inAppPurchaseV2": link("inAppPurchases", product)}}]})
    after = store.prices(product)
    require([(t, p) for t, p, *_ in after] == [("USA", PRICE)], f"Price readback mismatch: {after}")
    print("VERIFIED Remove Ads is US $2.99", flush=True)


def main():
    request = json.loads(REQUEST.read_text())
    check_request(request)
    stage = request["stage"]
    if sys.argv[1:] == ["check"]:
        print(stage)
        return
    from ultttt_iap_price import normalize_shared_key
    import setup_starrun_iap
    normalize_shared_key()
    store = Store(delete_safe(setup_starrun_iap.apple))
    if stage == "status":
        show_status(store, request)
    elif stage == "draft":
        listing = json.loads(Path("ultttt/docs/app-store/proposed-1.1.json").read_text())
        make_draft(store, request, listing, "screenshots")
    elif stage == "submit":
        submit(store, request)
    elif stage == "price":
        set_price(store)


def delete_safe(apple):
    """The shared helper parses every reply as JSON, but Apple sends some with no body."""
    def call(method, path, body=None, params=None):
        try:
            return apple(method, path, body, params)
        except json.JSONDecodeError:
            require(method != "GET", "Empty reply to a read")
            return {}
    return call


if __name__ == "__main__":
    main()
