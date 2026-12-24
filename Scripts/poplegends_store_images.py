#!/usr/bin/env python3
"""Put the approved Pop Legends store images on the iOS 1.1 draft and the Google Play listing.

apple: screenshots, product page header and search results image for en-US on the editable 1.1.
       No review submission, build, text, price or privacy change.
play:  phone and tablet screenshots and the feature graphic for en-US. No text, track or release change.
"""
import base64, hashlib, io, json, os, re, sys, time
from pathlib import Path
from urllib.parse import urlparse

APP, BUNDLE, VERSION, LOCALE = "6843517985", "com.rsm.poplegends", "1.1", "en-US"
ART = Path("store-assets/poplegends")
REQUEST = Path(".github/poplegends-store-images.json")
SCENES = ["01-aim", "02-guardians", "03-powers", "04-heroes", "05-worlds", "06-popocalypse", "07-forge"]
FOLDERS = {"ios-phone": (1320, 2868), "ios-tablet": (2064, 2752), "play-phone": (1440, 2560)}
SINGLES = {"ios-header-3840x1646.png": (3840, 1646), "ios-search-3840x2560.jpg": (3840, 2560),
           "play-feature-1024x500.png": (1024, 500)}
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"}
OLD_SHOT = re.compile(r"poplegends-(phone|tablet)-v0\d\d-\d\d-[a-z]+\.png")
PLAY_SETS = {"phoneScreenshots": "play-phone", "sevenInchScreenshots": "ios-tablet", "tenInchScreenshots": "ios-tablet"}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sizes():
    out = {f"{folder}/{scene}.jpg": size for folder, size in FOLDERS.items() for scene in SCENES}
    return {**out, **SINGLES}


def check_files():
    from PIL import Image
    request = json.loads(REQUEST.read_text())
    require(request["bundleID"] == BUNDLE and request["version"] == VERSION and request["locale"] == LOCALE
            and request["ownerApproved"] is True, "Not the approved request")
    expected = sizes()
    require(set(request["sha256"]) == set(expected), "Unexpected image list")
    for name, size in expected.items():
        raw = (ART / name).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == request["sha256"][name], "Image changed: " + name)
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            require(im.size == size and im.mode == "RGB", f"Bad image {name} {im.size} {im.mode}")
        # Google Play allows 8 MB and a long side up to 2.3 times the short side.
        require(len(raw) < 8_000_000, "Too large: " + name)
        if name.startswith(("play-phone", "ios-tablet")):
            require(max(size) <= 3840 and max(size) <= 2.3 * min(size), "Not accepted by Google Play: " + name)
    print("Verified", len(expected), "approved images")


def shot_name(kind, scene):
    raw = (ART / f"ios-{kind}" / f"{scene}.jpg").read_bytes()
    return f"poplegends-{kind}-v11-{scene}-{hashlib.sha256(raw).hexdigest()[:8]}.jpg", raw


def plan_shots(kind, existing):
    """existing: file names already in the set. Returns (keep, remove). Images we don't recognize stay."""
    wanted = {shot_name(kind, s)[0] for s in SCENES}
    remove = [n for n in existing if n not in wanted
              and (OLD_SHOT.fullmatch(n) or n.startswith(f"poplegends-{kind}-v11-"))]
    keep = [n for n in existing if n not in wanted and n not in remove]
    return keep, remove


class Apple:
    ROOT = "https://api.appstoreconnect.apple.com/v1"

    def __init__(self):
        raw = os.environ["ASC_KEY_P8"].replace("\r", "").strip()
        if "BEGIN PRIVATE KEY" not in raw:
            raw = raw.replace("\\n", "\n")
        if "BEGIN PRIVATE KEY" not in raw:
            try:
                decoded = base64.b64decode(raw, validate=True).decode()
                raw = decoded if "BEGIN PRIVATE KEY" in decoded else raw
            except (ValueError, UnicodeDecodeError):
                pass
        if "BEGIN PRIVATE KEY" not in raw:
            body = re.sub(r"\s+", "", raw)
            raw = ("-----BEGIN PRIVATE KEY-----\n" + "\n".join(body[i:i + 64] for i in range(0, len(body), 64))
                   + "\n-----END PRIVATE KEY-----\n")
        self.key = raw

    def token(self):
        import jwt
        now = int(time.time())
        return jwt.encode({"iss": os.environ["ASC_ISSUER_ID"], "iat": now, "exp": now + 600, "aud": "appstoreconnect-v1"},
                          self.key, algorithm="ES256", headers={"kid": os.environ["ASC_KEY_ID"]})

    def api(self, method, path, body=None, params=None):
        import requests
        url = path if path.startswith(self.ROOT + "/") else self.ROOT + path
        require(url.startswith(self.ROOT + "/"), "Unexpected Apple URL")
        for attempt in range(4):
            r = requests.request(method, url, params=params, json=body, timeout=60,
                                 headers={"Authorization": "Bearer " + self.token(), "Accept": "application/json"})
            # Only repeat reads; a repeated write could create a duplicate.
            if method == "GET" and r.status_code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(4 * (attempt + 1))
                continue
            break
        if not r.ok:
            try:
                why = "; ".join(f"{e.get('code')}: {e.get('title')} {str(e.get('detail', ''))[:240]}" for e in r.json().get("errors", [])[:3])
            except ValueError:
                why = "unknown"
            raise RuntimeError(f"Apple {method} {path.split('?')[0]}: HTTP {r.status_code} {why}")
        return r.json() if r.content else {}

    def data(self, path, params=None):
        return self.api("GET", path, params=params).get("data")

    def rows(self, path, params=None):
        out = []
        while path:
            r = self.api("GET", path, params=params)
            out += r.get("data", [])
            path, params = r.get("links", {}).get("next"), None
        return out


def attr(item):
    return item.get("attributes", {})


def rel(kind, ident):
    return {"data": {"type": kind, "id": ident}}


def put_parts(operations, raw):
    import requests
    parts = sorted((int(o["offset"]), int(o["length"])) for o in operations)
    end = 0
    for offset, length in parts:
        require(offset == end and length > 0, "Invalid Apple byte ranges")
        end += length
    require(parts and end == len(raw), "Incomplete Apple upload operations")
    for o in operations:
        u = urlparse(o["url"])
        require(u.scheme == "https" and u.hostname and not u.username, "Unsafe Apple upload URL")
        offset, length = int(o["offset"]), int(o["length"])
        r = requests.request(o["method"], o["url"], data=raw[offset:offset + length], timeout=120, allow_redirects=False,
                             headers={h["name"]: h["value"] for h in o.get("requestHeaders", [])})
        require(r.ok, f"Apple byte upload HTTP {r.status_code}")


def screenshots(a, loc, kind, display):
    path = f"/appStoreVersionLocalizations/{loc}/appScreenshotSets"
    found = [s for s in a.rows(path, {"limit": 50}) if attr(s).get("screenshotDisplayType") == display]
    require(len(found) < 2, "Duplicate screenshot sets")
    target = found[0]["id"] if found else a.api("POST", "/appScreenshotSets", {"data": {"type": "appScreenshotSets",
        "attributes": {"screenshotDisplayType": display}, "relationships": {"appStoreVersionLocalization":
        rel("appStoreVersionLocalizations", loc)}}})["data"]["id"]
    shots = f"/appScreenshotSets/{target}/appScreenshots"

    def current():
        return {attr(x).get("fileName"): x for x in a.rows(shots, {"limit": 50})}

    def finished(ident):
        for _ in range(36):
            state = attr(a.data("/appScreenshots/" + ident)).get("assetDeliveryState") or {}
            if state.get("state") == "COMPLETE":
                return
            require(state.get("state") != "FAILED", f"Apple rejected a screenshot: {state.get('errors')}")
            time.sleep(5)
        raise RuntimeError("Apple is still processing a screenshot")

    now = current()
    keep, remove = plan_shots(kind, list(now))
    print(display, "existing", len(now), "replacing", len(remove), "keeping", keep, flush=True)
    require(len(keep) + len(SCENES) <= 10, "Not enough room without removing the owner's own screenshots")
    for scene in SCENES:
        name, raw = shot_name(kind, scene)
        now = current()
        if name in now:
            finished(now[name]["id"])
        else:
            if len(now) >= 10:
                old = remove.pop(0)
                a.api("DELETE", "/appScreenshots/" + now[old]["id"])
            shot = a.api("POST", "/appScreenshots", {"data": {"type": "appScreenshots",
                "attributes": {"fileName": name, "fileSize": len(raw)},
                "relationships": {"appScreenshotSet": rel("appScreenshotSets", target)}}})["data"]
            put_parts(attr(shot).get("uploadOperations", []), raw)
            a.api("PATCH", "/appScreenshots/" + shot["id"], {"data": {"type": "appScreenshots", "id": shot["id"],
                "attributes": {"uploaded": True, "sourceFileChecksum": hashlib.md5(raw).hexdigest()}}})
            finished(shot["id"])
        # The replacement is confirmed, so its predecessor can go.
        now = current()
        if remove and remove[0] in now:
            a.api("DELETE", "/appScreenshots/" + now[remove.pop(0)]["id"])
        print("Placed", display, name, flush=True)
    now = current()
    for old in remove:
        if old in now:
            a.api("DELETE", "/appScreenshots/" + now[old]["id"])
    now = current()
    order = [shot_name(kind, s)[0] for s in SCENES] + keep
    require(set(now) == set(order), "Unexpected screenshots after replacement: " + str(sorted(now)))
    a.api("PATCH", f"/appScreenshotSets/{target}/relationships/appScreenshots",
          {"data": [{"type": "appScreenshots", "id": now[n]["id"]} for n in order]})
    ids = [x["id"] for x in a.rows(f"/appScreenshotSets/{target}/relationships/appScreenshots", {"limit": 50})]
    require(ids == [now[n]["id"] for n in order], "Screenshot order was not saved")
    print("VERIFIED", display, len(order), "screenshots in order", flush=True)


def retire_small_iphone_set(a, loc):
    """Old 6.1-inch shots would still show on smaller iPhones. Without them Apple scales the new 6.9-inch set."""
    for s in a.rows(f"/appStoreVersionLocalizations/{loc}/appScreenshotSets", {"limit": 50}):
        if attr(s).get("screenshotDisplayType") != "APP_IPHONE_61":
            continue
        names = [attr(x).get("fileName", "") for x in a.rows(f"/appScreenshotSets/{s['id']}/appScreenshots", {"limit": 50})]
        if all(OLD_SHOT.fullmatch(n) for n in names):
            a.api("DELETE", "/appScreenshotSets/" + s["id"])
            print("Removed", len(names), "outdated 6.1-inch screenshots", flush=True)
        else:
            print("::warning::Kept the 6.1-inch set because it has images this job did not make:", names)


def creative(a, loc, placement, filename):
    from PIL import Image
    from upload_ultttt_creative import CATEGORY, READY, groups_for, placement_ready
    source = (ART / filename).read_bytes()
    with Image.open(io.BytesIO(source)) as im:
        size, buffer = im.size, io.BytesIO()
        im.convert("RGB").save(buffer, "PNG", optimize=True)
    raw = buffer.getvalue()
    name = f"Pop Legends 1.1 {placement} {hashlib.sha256(source).hexdigest()[:12]}"
    file_name = "PopLegends-" + ("Header" if "HEADER" in placement else "Search-Results") + ".png"
    ref = a.rows("/appAssetLibraryRefData")
    require(len(ref) == 1, "Expected one Apple reference catalog")
    group, specs = groups_for(attr(ref[0]), placement, *size, len(raw))
    library = a.data(f"/apps/{APP}/assetLibrary")["id"]
    existing = a.rows(f"/appAssetLibraries/{library}/images", {"filter[referenceName]": name, "limit": 100})
    require(len(existing) < 2, "Duplicate creative image")
    where = f"/appStoreVersionLocalizations/{loc}/placements"
    query = {"filter[placementType]": placement, "filter[placementGroup]": group, "include": "image", "limit": 100}

    def image_of(p):
        return ((p.get("relationships", {}).get("image") or {}).get("data") or {}).get("id")

    placed = a.rows(where, query)
    mine = existing[0]["id"] if existing else None
    require(not placed or (len(placed) == 1 and image_of(placed[0]) == mine), "Another image is already placed; not replacing it")
    if existing:
        item = existing[0]
    else:
        item = a.api("POST", "/appAssetLibraryImages", {"data": {"type": "appAssetLibraryImages", "attributes":
            {"fileName": file_name, "fileSize": len(raw), "category": CATEGORY, "referenceName": name},
            "relationships": {"assetLibrary": rel("appAssetLibraries", library)}}})["data"]
        put_parts(attr(item).get("uploadOperations", []), raw)
        a.api("PATCH", "/appAssetLibraryImages/" + item["id"], {"data": {"type": "appAssetLibraryImages",
            "id": item["id"], "attributes": {"uploaded": True}}})
    for _ in range(36):
        item = a.data("/appAssetLibraryImages/" + item["id"])
        if attr(item).get("state") in READY:
            break
        require(attr(item).get("state") not in ("FAILED", "REJECTED", "ARCHIVED"), f"Apple rejected {file_name}")
        time.sleep(5)
    else:
        raise RuntimeError("Apple is still processing " + file_name)
    require(attr(item).get("specId") in specs, "Apple matched an unexpected image spec")
    if not placed:
        a.api("POST", "/appAssetLibraryPlacements", {"data": {"type": "appAssetLibraryPlacements",
            "attributes": {"placementType": placement, "placementGroup": group}, "relationships": {
            "image": rel("appAssetLibraryImages", item["id"]),
            "appStoreVersionLocalization": rel("appStoreVersionLocalizations", loc)}}})
    after = a.rows(where, query)
    require(len(after) == 1 and image_of(after[0]) == item["id"] and placement_ready(attr(after[0]).get("state")),
            "Placement was not saved")
    print("VERIFIED", placement, size, attr(after[0]).get("state"), flush=True)


def apple():
    a = Apple()
    apps = a.rows("/apps", {"filter[bundleId]": BUNDLE, "limit": 10})
    require(len(apps) == 1 and apps[0]["id"] == APP, "Wrong Apple app")
    versions = [v for v in a.rows(f"/apps/{APP}/appStoreVersions", {"limit": 100}) if attr(v).get("platform") == "IOS"]
    print("iOS versions:", [(attr(v).get("versionString"), attr(v).get("appStoreState")) for v in versions], flush=True)
    draft = [v for v in versions if attr(v).get("versionString") == VERSION and attr(v).get("appStoreState") in EDITABLE]
    require(len(draft) == 1, "No editable iOS 1.1 draft; nothing changed")
    locs = [x for x in a.rows(f"/appStoreVersions/{draft[0]['id']}/appStoreVersionLocalizations", {"limit": 50})
            if attr(x).get("locale") == LOCALE]
    require(len(locs) == 1, "Expected one en-US localization")
    loc, failed = locs[0]["id"], []

    def phone():
        screenshots(a, loc, "phone", "APP_IPHONE_67")
        retire_small_iphone_set(a, loc)

    # Each part is independent, so one refusal does not hold back the others.
    for label, step in [("iPhone screenshots", phone),
                        ("iPad screenshots", lambda: screenshots(a, loc, "tablet", "APP_IPAD_PRO_3GEN_129")),
                        ("header", lambda: creative(a, loc, "PRODUCT_PAGE_HEADER_ASSET", "ios-header-3840x1646.png")),
                        ("search results", lambda: creative(a, loc, "APP_STORE_SEARCH_RESULTS_ASSET", "ios-search-3840x2560.jpg"))]:
        try:
            step()
        except Exception as error:  # reported below, and the job fails
            failed.append(label)
            print(f"::error::{label}: {str(error)[:600]}", flush=True)
    require(not failed, "Not finished: " + ", ".join(failed))
    print("All images are on the iOS 1.1 draft. Not submitted for review.")


def play():
    import requests
    base = "https://androidpublisher.googleapis.com/{}androidpublisher/v3/applications/" + BUNDLE
    headers = {"Authorization": "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]}

    def call(method, path, upload=False, **kw):
        extra = kw.pop("headers", {})
        r = requests.request(method, base.format("upload/" if upload else "") + path, headers={**headers, **extra}, timeout=120, **kw)
        require(r.ok, f"Play {method} {path.split('/', 3)[-1]}: HTTP {r.status_code} {r.text[:600]}")
        return r.json() if r.content else {}

    plan = {kind: [ART / folder / f"{s}.jpg" for s in SCENES] for kind, folder in PLAY_SETS.items()}
    plan["featureGraphic"] = [ART / "play-feature-1024x500.png"]

    def state(edit):
        listing = call("GET", f"/edits/{edit}/listings/{LOCALE}")
        tracks = {t["track"]: t.get("releases", []) for t in call("GET", f"/edits/{edit}/tracks")["tracks"]}
        images = {k: [i.get("sha256") for i in call("GET", f"/edits/{edit}/listings/{LOCALE}/{k}").get("images", [])] for k in plan}
        return listing, tracks, images

    wanted = {k: [hashlib.sha256(p.read_bytes()).hexdigest() for p in files] for k, files in plan.items()}
    edit = call("POST", "/edits", json={})["id"]
    open_edit = True
    try:
        listing, tracks, images = state(edit)
        print("Tracks:", {t: [(r.get("status"), r.get("versionCodes")) for r in rs] for t, rs in tracks.items()})
        print("Images now:", {k: len(v) for k, v in images.items()}, flush=True)
        require(listing.get("title") == "Pop Legends", "Unexpected Play listing")
        if images != wanted:
            for kind, files in plan.items():
                call("DELETE", f"/edits/{edit}/listings/{LOCALE}/{kind}")
                for p in files:
                    mime = "image/png" if p.suffix == ".png" else "image/jpeg"
                    got = call("POST", f"/edits/{edit}/listings/{LOCALE}/{kind}", upload=True, params={"uploadType": "media"},
                               data=p.read_bytes(), headers={"Content-Type": mime})
                    require(got.get("image", {}).get("id"), "Play did not accept " + p.name)
                print("Uploaded", kind, len(files), flush=True)
            after = state(edit)
            require(after == (listing, tracks, wanted), "Text, releases or image order changed unexpectedly; nothing saved")
            # Never pull back something Google is already reviewing.
            call("POST", f"/edits/{edit}:commit", params={"changesInReviewBehavior": "ERROR_IF_IN_REVIEW"})
            open_edit = False
    finally:
        if open_edit:
            call("DELETE", f"/edits/{edit}")
    edit = call("POST", "/edits", json={})["id"]
    try:
        require(state(edit) == (listing, tracks, wanted), "Saved Play listing does not match")
        print("VERIFIED Google Play listing images:", {k: len(v) for k, v in wanted.items()})
    finally:
        call("DELETE", f"/edits/{edit}")


if __name__ == "__main__":
    check_files()
    {"check": lambda: None, "apple": apple, "play": play}[sys.argv[1]]()
