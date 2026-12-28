#!/usr/bin/env python3
"""Apply the owner-approved 1.1 listing text to an existing editable iOS draft.

Changes only name, subtitle, keywords and description for en-US and en-GB.
Never creates a version, attaches a build, changes prices or screenshots,
submits for review or releases. Text comes from docs/app-store/proposed-1.1.json
at the pinned Ultttt commit. `test` runs offline; `apply` needs credentials.
"""
import json
import os
from pathlib import Path
import re
import sys

from ultttt_identity import PROPOSED, is_app_store_name

APP = "6835609349"
BUNDLE = "com.killjoy00.ultttt"
VERSION = "1.1"
LOCALES = ("en-US", "en-GB")
REQUEST = Path(".github/ultttt-listing-v11-request.json")
COPIED = {
    "appInfoLocalizations": ("privacyPolicyUrl", "privacyChoicesUrl"),
    "appStoreVersionLocalizations": ("supportUrl", "marketingUrl", "promotionalText", "whatsNew"),
}
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "METADATA_REJECTED", "REJECTED"}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_request(r):
    require(r.get("repository") == "killjoy00/Ultttt" and r.get("bundleID") == BUNDLE, "Wrong app")
    require(r.get("version") == VERSION, "Wrong version")
    require(r.get("ownerApproved") is True, "The owner has not approved this listing")
    require(re.fullmatch(r"[a-f0-9]{40}", r.get("sha", "")), "Missing immutable source")


def check_listing(listing):
    for locale in LOCALES:
        text = listing[locale]
        words = text["keywords"].split(",")
        require(2 <= len(text["appName"]) <= 30, locale + " name length")
        require(len(text["subtitle"]) <= 30, locale + " subtitle length")
        require(len(text["keywords"].encode()) <= 100, locale + " keyword bytes")
        require(all(len(w) > 2 and w == w.strip() for w in words), locale + " keyword too short or padded")
        require(len(set(words)) == len(words), locale + " repeated keyword")
        used = set(re.findall(r"[a-z0-9]+", (text["appName"] + " " + text["subtitle"]).lower()))
        require(not used & set(words), locale + " keyword already in name or subtitle")
        require(len(text["description"]) <= 4000, locale + " description length")
    require(listing["en-US"]["appName"] == PROPOSED, "Name differs from ultttt_identity.py")


def plan(listing, locale):
    text = listing[locale]
    return {
        "appInfoLocalizations": {"name": text["appName"], "subtitle": text["subtitle"]},
        "appStoreVersionLocalizations": {"keywords": text["keywords"], "description": text["description"]},
    }


def attrs(row):
    return row.get("attributes", {})


def state(row):
    return attrs(row).get("appStoreState") or attrs(row).get("appVersionState") or attrs(row).get("state")


def one(rows, predicate, label):
    found = [r for r in rows if predicate(r)]
    require(len(found) == 1, "Expected exactly one " + label)
    return found[0]


def apply(apple, listing, number=VERSION):
    app = one(apple("GET", "/v1/apps", params={"filter[bundleId]": BUNDLE, "limit": 5})["data"],
              lambda a: a["id"] == APP and attrs(a).get("bundleId") == BUNDLE, "app")
    require(is_app_store_name(attrs(app).get("name")), "Unexpected current App Store name")
    version = one(apple("GET", f"/v1/apps/{APP}/appStoreVersions", params={"limit": 50})["data"],
                  lambda v: attrs(v).get("platform") == "IOS" and attrs(v).get("versionString") == number
                  and state(v) in EDITABLE, f"editable iOS {number} draft")
    info = one(apple("GET", f"/v1/apps/{APP}/appInfos", params={"limit": 50})["data"],
               lambda i: state(i) in EDITABLE, "editable app information")
    parents = {
        "appInfoLocalizations": ("appInfo", "appInfos", info["id"], f"/v1/appInfos/{info['id']}"),
        "appStoreVersionLocalizations": ("appStoreVersion", "appStoreVersions", version["id"],
                                         f"/v1/appStoreVersions/{version['id']}"),
    }
    for locale in LOCALES:
        for kind, desired in plan(listing, locale).items():
            relation, parent_type, parent_id, base = parents[kind]
            rows = apple("GET", f"{base}/{kind}", params={"limit": 100})["data"]
            row = next((r for r in rows if attrs(r).get("locale") == locale), None)
            if row is None:
                require(locale != "en-US", "The en-US localization must already exist")
                # A new locale needs the links and notes en-US already has.
                source = attrs(one(rows, lambda r: attrs(r).get("locale") == "en-US", "en-US row"))
                copied = {k: source[k] for k in COPIED[kind] if source.get(k)}
                row = apple("POST", f"/v1/{kind}", {"data": {
                    "type": kind, "attributes": {"locale": locale, **copied, **desired},
                    "relationships": {relation: {"data": {"type": parent_type, "id": parent_id}}}}})["data"]
            changes = {k: v for k, v in desired.items() if attrs(row).get(k) != v}
            if changes:
                print("Before", locale, {k: attrs(row).get(k) for k in changes}, flush=True)
                apple("PATCH", f"/v1/{kind}/{row['id']}",
                      {"data": {"type": kind, "id": row["id"], "attributes": changes}})
            after = attrs(apple("GET", f"/v1/{kind}/{row['id']}")["data"])
            require(all(after.get(k) == v for k, v in desired.items()), "Apple readback mismatch")
            print("VERIFIED", locale, kind, flush=True)
    print(f"Listing text saved to the {number} draft. Nothing was submitted or released.")


def main():
    request = json.loads(REQUEST.read_text())
    check_request(request)
    listing = json.loads(Path("ultttt/docs/app-store/proposed-1.1.json").read_text())
    check_listing(listing)
    from ultttt_iap_price import normalize_shared_key
    from setup_starrun_iap import apple
    require(os.environ.get("ASC_KEY_ID"), "Missing Apple credentials")
    normalize_shared_key()
    apply(apple, listing)


if __name__ == "__main__":
    require(sys.argv[1:] == ["apply"], "Usage: ultttt_listing_v11.py apply")
    main()
