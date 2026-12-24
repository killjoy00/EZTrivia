"""Star/Run en-US store imagery. No binary upload, version creation or Apple submission."""
import hashlib
import os
from pathlib import Path
import sys
from urllib.parse import urlencode

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts"))
ART = ROOT / "store-art/starrun"
BUNDLE = "com.rsm.starrun"
APP = "6834231994"
SCREEN = "APP_SCREENSHOT"
HEADER = "PRODUCT_PAGE_HEADER_ASSET"
SHOTS = ["01-wave-4-700.png", "02-boss-3-240.png", "03-cards.png",
         "04-wave-2-760.png", "05-ships.png", "06-hangar-weapons.png"]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def validate():
    sizes = {"ios/header.png": (3840, 1646), "android/feature.png": (1024, 500)}
    for name in SHOTS:
        sizes["ios/" + name] = (1320, 2868)
        sizes["android/" + name] = (1080, 1920)
    manifest = (ROOT / ".github/starrun-artwork.sha256").read_text().splitlines()
    hashes = {path: digest for digest, path in (line.split() for line in manifest)}
    require(len(manifest) == len(sizes) and hashes.keys() == sizes.keys(), "Unexpected manifest")
    require(len(set(hashes.values())) == len(sizes), "Duplicate image")
    for name, dims in sizes.items():
        path = ART / name
        require(hashlib.sha256(path.read_bytes()).hexdigest() == hashes[name], "Image drift " + name)
        with Image.open(path) as im:
            im.load()
            require(im.size == dims and im.format == "PNG" and im.mode == "RGB", "Image format " + name)
    print("Verified 14 unique opaque PNG files, dimensions and digests")
    return hashes


def play():
    import requests
    from sync_starrun_play_listing import BASE, PACKAGE, LANGUAGE, upload_image, commit_safely, checked

    require(PACKAGE == BUNDLE and LANGUAGE == "en-US", "Wrong Play target")
    client = requests.Session()
    client.headers["Authorization"] = "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]
    plans = {"featureGraphic": [ART / "android/feature.png"],
             "phoneScreenshots": [ART / "android" / name for name in SHOTS]}
    ids = {}
    for readback in (False, True):
        edit = checked(client.post(BASE + "/edits", json={}, timeout=60), "Create edit").json()["id"]
        uri = BASE + "/edits/" + edit
        listing = uri + "/listings/en-US"
        try:
            require(checked(client.get(listing, timeout=60), "Read listing").json()["title"] == "Star/Run",
                    "Unexpected title")
            releases = checked(client.get(uri + "/tracks/production", timeout=60), "Read track").json()["releases"]
            require(len(releases) == 1 and releases[0]["status"] == "completed"
                    and list(map(str, releases[0]["versionCodes"])) == ["17"], "Production changed")
            for kind, paths in plans.items():
                url = listing + "/" + kind
                if not readback:
                    checked(client.delete(url, timeout=60), "Clear " + kind, (200, 404))
                    ids[kind] = [upload_image(client, edit, kind, path) for path in paths]
                images = checked(client.get(url, timeout=60), "Verify " + kind).json()["images"]
                require([str(x["id"]) for x in images] == ids[kind], "Unexpected " + kind + " order")
                for row, path in zip(images, paths):
                    if row.get("sha256"):
                        require(row["sha256"].lower() == hashlib.sha256(path.read_bytes()).hexdigest(),
                                "Play checksum " + path.name)
            if not readback:
                commit_safely(client, edit)
                edit = None
        finally:
            if edit:
                client.delete(uri, timeout=45)
    print("Verified feature graphic and six ordered screenshots in fresh Play edit for production 17")


def apple(hashes):
    import upload_eztrivia_ios14_artwork as asc
    from upload_ultttt_creative import only, groups_for, attrs, placement_ready

    asc.ART = ART / "ios"
    get = asc.all_items
    app = only(get("/v1/apps?filter[bundleId]=" + BUNDLE),
               lambda x: x["id"] == APP and attrs(x)["bundleId"] == BUNDLE, "Star/Run")
    base = "/v1/apps/" + app["id"]
    version = only(get(base + "/appStoreVersions?limit=200"),
                   lambda x: attrs(x)["platform"] == "IOS" and attrs(x)["versionString"] == "1.1"
                   and attrs(x)["appStoreState"] == "PREPARE_FOR_SUBMISSION", "editable iOS 1.1")
    loc = only(get("/v1/appStoreVersions/" + version["id"] + "/appStoreVersionLocalizations?limit=200"),
               lambda x: attrs(x)["locale"] == "en-US", "US English")["id"]
    library = asc.request("GET", base + "/assetLibrary")["data"]["id"]
    ref = get("/v1/appAssetLibraryRefData")[0]["attributes"]
    header_group, _ = groups_for(ref, HEADER, 3840, 1646, (asc.ART / "header.png").stat().st_size)
    groups = {HEADER: header_group, SCREEN: asc.IPHONE_GROUP}
    categories = {HEADER: "CREATIVE_ASSETS", SCREEN: "APP_SCREENSHOTS_AND_PREVIEWS"}
    require(groups[SCREEN] in asc.group_options(ref, SCREEN, (1320, 2868), categories[SCREEN]),
            "Unexpected Apple screen profile")

    def placements(kind):
        query = urlencode({"limit": 200, "sort": "placementGroupPosition", "include": "image",
                           "filter[placementType]": kind, "filter[placementGroup]": groups[kind]})
        rows = get("/v1/appStoreVersionLocalizations/" + loc + "/placements?" + query)
        require(all(attrs(r)["placementType"] == kind and attrs(r)["placementGroup"] == groups[kind]
                    and asc.placement_asset_id(r) for r in rows), "Incomplete placement inventory")
        return rows

    def current(kind):
        return [asc.placement_asset_id(r) for r in placements(kind)]

    previous = {kind: current(kind) for kind in groups}
    print("Previous counts", {k: len(v) for k, v in previous.items()})
    cache = get("/v1/appAssetLibraries/" + library + "/images?limit=200")
    desired = {HEADER: [], SCREEN: []}
    for kind, names in ((HEADER, ["header.png"]), (SCREEN, SHOTS)):
        for name in names:
            label = "StarRun 1.1 " + name[:-4] + " " + hashes["ios/" + name][:12]
            asset = asc.stage_image(name, categories[kind], label, library, cache)
            data = attrs(asc.request("GET", "/v1/appAssetLibraryImages/" + asset)["data"])
            img = data["imageAsset"]
            require((img["width"], img["height"]) == asc.image_dimensions(asc.ART / name)
                    and data["category"] == categories[kind], "Processed image mismatch")
            desired[kind].append(asset)

    def replace(kind, target):
        # Remove only placement links. All old library images remain available.
        rows = placements(kind)
        if [asc.placement_asset_id(r) for r in rows] == target:
            return
        for r in rows:
            asc.request("DELETE", "/v1/appAssetLibraryPlacements/" + r["id"])
        ordered = [asc.create_placement(asset, kind, groups[kind], loc) for asset in target]
        if len(ordered) > 1 and current(kind) != target:
            asc.request("POST", "/v1/appAssetLibraryPlacementOrderingRequests", {"data": {
                "type": "appAssetLibraryPlacementOrderingRequests",
                "attributes": {"placementGroup": groups[kind]},
                "relationships": {"orderedPlacements": {"data": [
                    {"type": "appAssetLibraryPlacements", "id": pid} for pid in ordered]},
                    "appStoreVersionLocalization": asc.rel("appStoreVersionLocalizations", loc)}}})
        require(current(kind) == target, "Apple placement order mismatch")

    touched = []
    try:
        for kind in groups:
            require(current(kind) == previous[kind], "Concurrent Apple change")
            if previous[kind] != desired[kind]:
                touched.append(kind)
                replace(kind, desired[kind])
        for kind in groups:
            require(current(kind) == desired[kind] and all(placement_ready(attrs(r)["state"])
                    for r in placements(kind)), "Unexpected placement state")
    except Exception:
        for kind in reversed(touched):
            try:
                replace(kind, previous[kind])
            except Exception:
                print("::error::Check recovery of " + kind)
        raise
    print("Verified header and six ordered iPhone screenshots on en-US iOS 1.1 draft. No submission.")


if __name__ == "__main__":
    checksums = validate()
    if sys.argv[1:] != ["validate"]:
        require(os.environ.get("GITHUB_REPOSITORY") == "killjoy00/EZTrivia"
                and os.environ.get("GITHUB_REF") == "refs/heads/main"
                and os.environ.get("GITHUB_EVENT_NAME") == "push", "Protected main push only")
        if sys.argv[1:] == ["ios"]:
            apple(checksums)
        elif sys.argv[1:] == ["android"]:
            play()
        else:
            raise ValueError("Invalid target")
