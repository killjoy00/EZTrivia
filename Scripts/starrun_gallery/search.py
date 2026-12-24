"""Fill only the empty Star/Run search placement. Inspect Android without committing an edit."""
import hashlib
import os
import sys
from urllib.parse import urlencode

from PIL import Image
from publish import APP, ART, BUNDLE, ROOT, SHOTS, require, validate

KIND = "APP_STORE_SEARCH_RESULTS_ASSET"
FILE = ART / "ios/search.png"


def verify():
    digest, path = (ROOT / ".github/starrun-search.sha256").read_text().split()
    require(path == "store-art/starrun/ios/search.png" and hashlib.sha256(FILE.read_bytes()).hexdigest() == digest,
            "Unrecognized search artwork")
    with Image.open(FILE) as im:
        im.load()
        require(im.size == (3840, 2560) and im.mode == "RGB" and im.format == "PNG", "Search format")
    print("Verified opaque 3840x2560 search PNG")
    return digest


def apple(digest):
    import portfolio_apple_status as status
    import upload_eztrivia_ios14_artwork as a
    from upload_ultttt_creative import attrs, groups_for, only, placement_ready

    release = status.collect(BUNDLE, status.api(status.token()))
    print("Apple versions", release["versions"], "latest TestFlight", release["builds"][:1])
    get = a.all_items
    app = only(get("/v1/apps?filter[bundleId]=" + BUNDLE),
               lambda x: x["id"] == APP and attrs(x)["bundleId"] == BUNDLE, "Star/Run")
    base = "/v1/apps/" + app["id"]
    version = only(get(base + "/appStoreVersions?limit=100"),
                   lambda x: attrs(x)["platform"] == "IOS" and attrs(x)["versionString"] == "1.1"
                   and attrs(x)["appStoreState"] == "PREPARE_FOR_SUBMISSION", "editable 1.1 draft")
    loc = only(get("/v1/appStoreVersions/" + version["id"] + "/appStoreVersionLocalizations?limit=100"),
               lambda x: attrs(x)["locale"] == "en-US", "English (US)")["id"]
    library = a.request("GET", base + "/assetLibrary")["data"]["id"]
    ref = get("/v1/appAssetLibraryRefData")[0]["attributes"]
    group, specs = groups_for(ref, KIND, 3840, 2560, FILE.stat().st_size)
    label = "StarRun 1.1 Search " + digest[:12]
    cache = get("/v1/appAssetLibraries/" + library + "/images?" +
                urlencode({"filter[referenceName]": label, "limit": 100}))
    require(len(cache) <= 1, "Ambiguous search asset")
    query = urlencode({"filter[placementType]": KIND, "filter[placementGroup]": group,
                       "include": "image", "limit": 100})
    link = "/v1/appStoreVersionLocalizations/" + loc + "/placements?" + query
    before = get(link)
    require(not before or (len(before) == 1 and cache and a.placement_asset_id(before[0]) == cache[0]["id"]),
            "Preserving another search placement")
    a.ART = FILE.parent
    asset = a.stage_image(FILE.name, "CREATIVE_ASSETS", label, library, cache)
    result = attrs(a.request("GET", "/v1/appAssetLibraryImages/" + asset)["data"])
    image = result["imageAsset"]
    require(result["specId"] in specs and (image["width"], image["height"]) == (3840, 2560),
            "Processed search art mismatch")
    if not before:
        require(not get(link), "Search placement changed during processing")
        a.create_placement(asset, KIND, group, loc)
    final = get(link)
    require(len(final) == 1 and a.placement_asset_id(final[0]) == asset and
            attrs(final[0])["placementType"] == KIND and placement_ready(attrs(final[0])["state"]),
            "Search placement did not verify")
    print("Verified iOS 1.1 draft en-US search result image, 3840x2560", attrs(final[0])["state"])


def android():
    import requests
    import portfolio_play_status as status
    from sync_starrun_play_listing import BASE, PACKAGE, checked

    require(PACKAGE == BUNDLE, "Unexpected package")
    hashes = validate()
    token = os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]
    print("Play production", status.collect(BUNDLE, "production", status.reader(token)))
    client = requests.Session()
    client.headers["Authorization"] = "Bearer " + token
    edit = checked(client.post(BASE + "/edits", json={}, timeout=50), "Readback edit").json()["id"]
    uri = BASE + "/edits/" + edit
    try:
        listings = checked(client.get(uri + "/listings", timeout=50), "Read locales").json()["listings"]
        print("Play locales", [item["language"] for item in listings])
        expected = [hashes["android/" + name] for name in SHOTS]
        for kind in ("sevenInchScreenshots", "tenInchScreenshots", "phoneScreenshots"):
            response = checked(client.get(uri + "/listings/en-US/" + kind, timeout=50), kind, (200, 404))
            images = response.json().get("images", []) if response.status_code == 200 else []
            actual = [row.get("sha256", "").lower() for row in images]
            print(kind, "count", len(actual), "matches", sum(value in expected for value in actual))
            if kind == "phoneScreenshots":
                require(actual == expected, "Gallery differs from the approved six. No changes made.")
                print("All six phone screenshot hashes and positions match. No legacy phone images.")
    finally:
        client.delete(uri, timeout=40)


if __name__ == "__main__":
    checksum = verify()
    if sys.argv[1:] != ["verify"]:
        require(os.environ.get("GITHUB_REPOSITORY") == "killjoy00/EZTrivia" and
                os.environ.get("GITHUB_REF") == "refs/heads/main" and os.environ.get("GITHUB_EVENT_NAME") == "push",
                "Only a main push can access the stores")
        if sys.argv[1:] == ["ios"]:
            apple(checksum)
        elif sys.argv[1:] == ["android"]:
            android()
        else:
            raise ValueError("Unexpected mode")
