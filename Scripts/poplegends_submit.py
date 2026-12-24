#!/usr/bin/env python3
"""Submit Pop Legends 1.1 to App Review with its full game purchase, as the owner asked.

Everything is checked before anything is sent. Price, privacy answers, images, review
contact and the release setting stay as they are in App Store Connect.
"""
import json
import re
import time
from pathlib import Path

import setup_starrun_iap as store
from ultttt_iap_price import normalize_shared_key

APP, BUNDLE, VERSION = "6843517985", "com.rsm.poplegends", "1.1"
SKU = "com.rsm.poplegends.fullgame"
LAST_FREE_BUILD = 100093
REQUEST = Path(".github/poplegends-ios-submit.json")
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"}
BUSY = {"WAITING_FOR_REVIEW", "IN_REVIEW", "UNRESOLVED_ISSUES", "CANCELING", "COMPLETING"}
SENT = {"WAITING_FOR_REVIEW", "IN_REVIEW"}


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def api(method, path, body=None, params=None):
    return store.apple(method, path, body, params)


def get(path, **params):
    return api("GET", path, params=params or None)["data"]


def attr(item):
    return item.get("attributes", {})


def link(kind, ident):
    return {"data": {"type": kind, "id": ident}}


def change(kind, ident, values):
    """Save the values, then read them back."""
    path = f"/v1/{kind}/{ident}"
    if any(attr(get(path)).get(k) != v for k, v in values.items()):
        api("PATCH", path, {"data": {"type": kind, "id": ident, "attributes": values}})
    saved = attr(get(path))
    require(all(saved.get(k) == v for k, v in values.items()), f"Apple did not save {sorted(values)}")


def check_request(request):
    require(request["bundleID"] == BUNDLE and request["appStoreId"] == APP and request["version"] == VERSION
            and request["productID"] == SKU and request["ownerApproved"] is True, "Not the approved request")
    require(re.fullmatch(r"\d+", request["build"]) and int(request["build"]) > LAST_FREE_BUILD,
            "Name the exact build that sells the full game")
    for key in ("description", "whatsNew", "reviewNotes"):
        require(0 < len(request[key]) <= 4000, "Text length: " + key)
    return request


def find(request):
    """Read and check everything the submission needs. Changes nothing."""
    require(attr(get(f"/v1/apps/{APP}")).get("bundleId") == BUNDLE, "Wrong Apple app")
    versions = [v for v in get(f"/v1/apps/{APP}/appStoreVersions", limit=50) if attr(v).get("platform") == "IOS"]
    print("Versions:", [(attr(v)["versionString"], attr(v).get("appStoreState")) for v in versions], flush=True)
    drafts = [v for v in versions if attr(v).get("versionString") == VERSION]
    require(len(drafts) == 1 and attr(drafts[0]).get("appStoreState") in EDITABLE, "No editable 1.1 draft")
    version = drafts[0]
    print("Release after approval:", attr(version).get("releaseType"), flush=True)

    texts = get(f"/v1/appStoreVersions/{version['id']}/appStoreVersionLocalizations", limit=50)
    require([attr(t).get("locale") for t in texts] == ["en-US"], "Expected only en-US text")
    print("Current what's new:", json.dumps(attr(texts[0]).get("whatsNew")), flush=True)
    review = get(f"/v1/appStoreVersions/{version['id']}/appStoreReviewDetail")
    require(review and all(attr(review).get(k) for k in ("contactFirstName", "contactLastName", "contactPhone", "contactEmail")),
            "The App Review contact details are incomplete")

    builds = [b for b in get("/v1/builds", **{"filter[app]": APP, "filter[version]": request["build"], "limit": 20})
              if attr(get(f"/v1/builds/{b['id']}/preReleaseVersion")).get("version") == VERSION]
    require(len(builds) == 1 and attr(builds[0]).get("processingState") == "VALID" and not attr(builds[0]).get("expired"),
            "The build is not ready")

    products = [p for p in get(f"/v1/apps/{APP}/inAppPurchasesV2", limit=50) if attr(p).get("productId") == SKU]
    require(len(products) == 1 and attr(products[0]).get("state") == "READY_TO_SUBMIT",
            "The purchase is not ready: " + str([attr(p).get("state") for p in products]))
    sale = [v for v in get(f"/v2/inAppPurchases/{products[0]['id']}/versions", limit=20)
            if attr(v).get("state") in ("PREPARE_FOR_SUBMISSION", "READY_FOR_REVIEW")]
    require(len(sale) == 1, "Expected one purchase draft")

    submissions = get(f"/v1/apps/{APP}/reviewSubmissions", **{"filter[platform]": "IOS", "limit": 50})
    busy = [attr(s)["state"] for s in submissions if attr(s).get("state") in BUSY]
    require(not busy, f"Apple already has a submission: {busy}")
    waiting = [s for s in submissions if attr(s).get("state") == "READY_FOR_REVIEW"]
    require(len(waiting) < 2, "More than one unsent submission")
    return version, texts[0], review, builds[0], sale[0], (waiting or [None])[0]


def contents(submission):
    """The version and purchase in a submission, as {(type, id)}."""
    rows = api("GET", f"/v1/reviewSubmissions/{submission}/items",
               params={"include": "appStoreVersion,inAppPurchaseVersion", "limit": 50})["data"]
    return {(ref["data"]["type"], ref["data"]["id"]) if ref else ("other", row["id"]) for row in rows
            for ref in [next((r for r in row.get("relationships", {}).values() if r.get("data")), None)]}


def submit(request):
    version, text, review, build, sale, submission = find(request)
    vid = version["id"]
    wanted = {("appStoreVersions", vid), ("inAppPurchaseVersions", sale["id"])}
    if submission:
        extra = contents(submission["id"]) - wanted
        require(not extra, f"The unsent submission has other items: {extra}")

    change("appStoreVersionLocalizations", text["id"], {k: request[k] for k in ("description", "whatsNew")})
    change("appStoreReviewDetails", review["id"], {"notes": request["reviewNotes"], "demoAccountRequired": False})
    where = f"/v1/appStoreVersions/{vid}/relationships/build"
    if (get(where) or {}).get("id") != build["id"]:
        api("PATCH", where, link("builds", build["id"]))
    require((get(where) or {}).get("id") == build["id"], "The build was not attached")
    print("Saved the text, review notes and build", request["build"], flush=True)

    if not submission:
        submission = api("POST", "/v1/reviewSubmissions", {"data": {"type": "reviewSubmissions",
            "attributes": {"platform": "IOS"}, "relationships": {"app": link("apps", APP)}}})["data"]
    sid = submission["id"]
    for name, item in (("appStoreVersion", ("appStoreVersions", vid)),
                       ("inAppPurchaseVersion", ("inAppPurchaseVersions", sale["id"]))):
        if item not in contents(sid):
            api("POST", "/v1/reviewSubmissionItems", {"data": {"type": "reviewSubmissionItems",
                "relationships": {"reviewSubmission": link("reviewSubmissions", sid), name: link(*item)}}})
    # Never send the paid version without the purchase it needs.
    require(contents(sid) == wanted, "The submission must hold exactly version 1.1 and its purchase; not sent")
    api("PATCH", f"/v1/reviewSubmissions/{sid}", {"data": {"type": "reviewSubmissions", "id": sid,
                                                           "attributes": {"submitted": True}}})
    for _ in range(12):
        state = attr(get(f"/v1/reviewSubmissions/{sid}")).get("state")
        if state in SENT:
            print(f"VERIFIED Pop Legends {VERSION} ({request['build']}) and {SKU} submitted: {state}", flush=True)
            return
        time.sleep(5)
    raise SystemExit(f"Apple has not confirmed the submission; state {state}. Check before trying again.")


if __name__ == "__main__":
    approved = check_request(json.loads(REQUEST.read_text()))
    normalize_shared_key()
    submit(approved)
