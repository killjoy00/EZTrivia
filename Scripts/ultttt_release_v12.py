#!/usr/bin/env python3
"""Owner-approved App Store Connect steps for Ultimate Tic Tac Toe 1.2.

The request file names one stage:
  screenshots  capture and compose the daily puzzle picture, and read the store (no changes)
  draft        create or update the 1.2 draft: text, notes, the added picture and the build
  submit       send the prepared draft to App Review
Prices, the Remove Ads purchase and the existing pictures are never changed.
Every write is read back. A stage can be run again safely.
"""
import hashlib
import json
from pathlib import Path
import re
import sys
import time

import ultttt_listing_v11 as listing_tool
import ultttt_release_v11 as release
from ultttt_listing_v11 import APP, BUNDLE, LOCALES, attrs, one, require
from ultttt_release_v11 import SETS, link

VERSION = "1.2"
REQUEST = Path(".github/ultttt-release-v12-request.json")
PROPOSAL = Path("ultttt/docs/app-store/proposed-1.2.json")
STAGES = ("screenshots", "draft", "submit")
PICTURE = "ultttt-12-daily-puzzle.png"


def check_request(r):
    require(r.get("repository") == "killjoy00/Ultttt" and r.get("bundleID") == BUNDLE, "Wrong app")
    require(r.get("version") == VERSION and r.get("stage") in STAGES, "Wrong version or stage")
    require(re.fullmatch(r"[a-f0-9]{40}", r.get("sha", "")), "Missing immutable source")
    require(r.get("ownerApproved") is True, "The owner has not approved this")
    if r["stage"] != "screenshots":
        require(re.fullmatch(r"\d{6}", r.get("build", "")), "Name the exact build")
        require(re.fullmatch(r"\d+", r.get("screenshotsRun", "")), "Name the reviewed screenshot run")


def compose(captures, output, listing):
    from PIL import Image
    from ultttt_screenshots_v11 import compose as draw
    added = listing["addedScreenshot"]
    for locale in LOCALES:
        for device in SETS:
            with Image.open(Path(captures, locale, device, added["scene"] + ".png")) as capture:
                target = Path(output, locale, device, PICTURE)
                target.parent.mkdir(parents=True, exist_ok=True)
                image = draw(capture, added["title"], device)
                image.save(target, "PNG", optimize=True)
                print(target, image.size)


def add_screenshot(store, text, device, file, position):
    """Put one picture at a position and leave every other one, and their order, alone."""
    label = f"{attrs(text)['locale']} {SETS[device]}"
    group = one(store.get(f"/v1/appStoreVersionLocalizations/{text['id']}/appScreenshotSets", limit=50),
                lambda g: attrs(g)["screenshotDisplayType"] == SETS[device], label + " set")
    path = f"/v1/appScreenshotSets/{group['id']}/appScreenshots"
    checksum = hashlib.md5(file.read_bytes()).hexdigest()

    def ours(shot):
        return attrs(shot).get("fileName") == file.name

    before = store.get(path, limit=50)
    others = [s["id"] for s in before if not ours(s)]
    require(position - 1 <= len(others) <= 9, label + " has an unexpected number of pictures")
    print("Before", label, [attrs(s).get("fileName") for s in before], flush=True)
    current = [s for s in before if ours(s) and attrs(s).get("sourceFileChecksum") == checksum]
    for old in (s for s in before if ours(s) and s not in current[:1]):  # An older copy of this picture only.
        store.apple("DELETE", f"/v1/appScreenshots/{old['id']}")
    if not current:
        release.upload_screenshot(store, group, file, checksum)
    for _ in range(36):
        found = [s for s in store.get(path, limit=50) if ours(s)]
        if len(found) == 1 and (attrs(found[0]).get("assetDeliveryState") or {}).get("state") == "COMPLETE":
            break
        time.sleep(release.SAMPLE_WAIT)
    else:
        raise SystemExit("Apple has not finished processing the picture")
    release.order_screenshots(store, group, others[:position - 1] + [found[0]["id"]] + others[position - 1:])
    print("VERIFIED", label, [attrs(s).get("fileName") for s in store.get(path, limit=50)], flush=True)


def make_draft(store, request, listing, images):
    listing_tool.check_listing(listing)
    added = listing["addedScreenshot"]
    files = {(locale, device): Path(images, locale, device, PICTURE) for locale in LOCALES for device in SETS}
    require(all(f.is_file() for f in files.values()), "Missing screenshots")
    build = store.build(request["build"])
    rows = store.versions()
    live = release.newest_live(rows)
    if not any(attrs(v)["versionString"] == VERSION for v in rows):
        store.write("POST", "/v1/appStoreVersions", "appStoreVersions",
                    {"platform": "IOS", "versionString": VERSION, "releaseType": "AFTER_APPROVAL"},
                    app=link("apps", APP))
        print("Created the 1.2 draft", flush=True)
    version = store.draft()
    vid = version["id"]
    store.change("appStoreVersions", vid, {"releaseType": "AFTER_APPROVAL"})
    listing_tool.apply(store.apple, listing, VERSION)
    texts = store.get(f"/v1/appStoreVersions/{vid}/appStoreVersionLocalizations", limit=50)
    for locale in LOCALES:
        text = one(texts, lambda t: attrs(t)["locale"] == locale, locale + " text")
        store.change("appStoreVersionLocalizations", text["id"], {"whatsNew": listing[locale]["whatsNew"]})
        for device in SETS:
            add_screenshot(store, text, device, files[locale, device], added["position"])
    release.attach_build(store, vid, build)
    release.check_links(store, version)
    release.keep_game_center(store, live["id"], vid)
    print("The 1.2 draft is ready; nothing was submitted.", flush=True)


def submit(store, request):
    version = release.ready_version(store, request)
    require(attrs(version).get("releaseType") == "AFTER_APPROVAL", "The approved automatic release is not set")
    release.send(store, {"appStoreVersion": ("appStoreVersions", version["id"])})


def main():
    request = json.loads(REQUEST.read_text())
    check_request(request)
    if sys.argv[1:] == ["check"]:
        print(request["stage"])
        return
    listing = json.loads(PROPOSAL.read_text())
    if sys.argv[1:] == ["compose"]:
        compose("captures", "screenshots", listing)
        return
    from ultttt_iap_price import normalize_shared_key
    import setup_starrun_iap
    normalize_shared_key()
    store = release.Store(release.delete_safe(setup_starrun_iap.apple), version=VERSION)
    if request["stage"] == "screenshots":
        release.show_status(store, request)
    elif request["stage"] == "draft":
        make_draft(store, request, listing, "screenshots")
    elif request["stage"] == "submit":
        submit(store, request)


if __name__ == "__main__":
    main()
