"""Fill missing English listing assets for the verified Pop Legends draft only."""
import hashlib
import json
import pathlib
import sys
import os
import urllib.request
import urllib.error
from poplegends_android import PKG, play_api, request, require
from pop_recover import open_edit, inventory, releases

ROOT = pathlib.Path("preview")
FILES = {
    "icon": ["listing-preview/app-icon-512.png"],
    "featureGraphic": ["listing-preview/feature-graphic-1024x500.png"],
    "phoneScreenshots": ["poplegends/ui-preview/" + name + ".png" for name in
                         ["flow-opening-320", "objective-manta-core-320", "camp-play-320"]],
}
META = "listing-preview/listing-en-US.json"


def prepare():
    require(request()["version_code"] == 2, "Unexpected request")
    manifest = json.loads(pathlib.Path(".github/pop-listing.json").read_text())
    paths = [META] + sum(FILES.values(), [])
    require(manifest == {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in paths},
            "Listing inputs changed")
    meta = json.loads((ROOT / META).read_text())
    require(meta["title"] == "Pop Legends" and 0 < len(meta["shortDescription"]) <= 80
            and 0 < len(meta["fullDescription"]) <= 4000, "Bad listing")
    return {k: meta[k] for k in ("title", "shortDescription", "fullDescription")}


def upload(path, data):
    url = "https://androidpublisher.googleapis.com/upload/androidpublisher/v3/applications/" + PKG
    req = urllib.request.Request(url + path + "?uploadType=media", data=data,
        headers={"Authorization": "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"],
                 "Content-Type": "image/png"})
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            require(json.load(response).get("image", {}).get("id"), "Missing image acknowledgment")
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"Image upload failed (HTTP {err.code})") from None


def inspect(prefix, desired, after):
    _, tracks, _ = inventory(prefix)
    require(releases(tracks) == [("internal", "draft", ["2"])], "Unexpected release state")
    path = prefix + "/listings/en-US"
    listing = play_api("GET", path)
    for k, v in desired.items():
        require(listing.get(k) == v or (not after and k != "title" and not listing.get(k)),
                "Unexpected listing field: " + k)
    for kind, paths in FILES.items():
        images = play_api("GET", path + "/" + kind).get("images", [])
        require(isinstance(images, list) and len(images) == (len(paths) if after else 0),
                "Unexpected asset count for " + kind)
        print(kind, len(images))
    return path


def apply(desired):
    prefix = open_edit()
    committing = False
    try:
        path = inspect(prefix, desired, False)
        play_api("PATCH", path, json.dumps(desired).encode())
        for kind, paths in FILES.items():
            for item in paths:
                upload(path + "/" + kind, (ROOT / item).read_bytes())
        inspect(prefix, desired, True)
        committing = True
        play_api("POST", prefix + ":commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW", b"")
    finally:
        if not committing:
            play_api("DELETE", prefix)
    prefix = open_edit()
    try:
        inspect(prefix, desired, True)
        print("Confirmed English listing fields and assets with draft 2 unchanged.")
    finally:
        play_api("DELETE", prefix)


if __name__ == "__main__":
    desired = prepare()
    if sys.argv[1:] == ["--apply"]:
        apply(desired)
