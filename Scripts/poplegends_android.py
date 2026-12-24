#!/usr/bin/env python3
"""Validate Play candidate and guard authorized internal draft upload."""
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path("poplegends")
REQUEST = pathlib.Path(".github/poplegends-android-request.json")
PKG = "com.rsm.poplegends"
NS = "{http://schemas.android.com/apk/res/android}"
EXPECTED = {
    "repository": "killjoy00/Poplegends",
    "package": "com.rsm.poplegends",
    "source_sha": "f1f4797c431b63360cc76c1a82787014c10f9162",
    "reviewed_tree": "679a64b043357f5a4f2bd34887d8704492b204e5",
    "source_version": "0.27.0",
    "version_name": "0.27.0",
    "version_code": 3,
    "target": "internal-draft-upload",
    "track": "internal",
    "release_notes": "Redesigned Bloomwood introduction, new power choices, improved shooting, and save/retry recovery."
}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def validate_request(value):
    require(value == EXPECTED and type(value.get("version_code")) is int,
            "Request must be the exact approved code 3 candidate")
    return value

def request():
    value = json.loads(REQUEST.read_text())
    return validate_request(value)

def approve():
    r = request()
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        out.write("sha=" + r["source_sha"] + "\ntree=" + r["reviewed_tree"] + "\n")

def version_gradle(text, r):
    require(re.search(r'\bapplicationId\s+["\x27]com\.rsm\.poplegends["\x27]', text), "Wrong application ID")
    for key, value, pattern in (
        ("versionCode", str(r["version_code"]), r"\d+"),
        ("versionName", '"' + r["version_name"] + '"', r'["\x27][^"\x27]+["\x27]'),
    ):
        text, count = re.subn(r"(?m)^([ \t]*" + key + r"[ \t]+)" + pattern + r"[ \t]*$",
                              lambda m: m[1] + value, text)
        require(count == 1, "Missing or ambiguous Gradle " + key)
    return text

def prepare():
    from PIL import Image, ImageOps
    r = request()
    config = json.loads((ROOT / "capacitor.config.json").read_text())
    require(config["appId"] == PKG and config["appName"] == "Pop Legends", "Wrong source app")
    require(json.loads((ROOT / "package.json").read_text())["version"] == r["source_version"], "Wrong source version")
    gradle = ROOT / "android/app/build.gradle"
    gradle.write_text(version_gradle(gradle.read_text(), r))
    manifest = ROOT / "android/app/src/main/AndroidManifest.xml"
    # Modify only the generated main activity; preserve the Capacitor template.
    text = manifest.read_text()
    pattern = r'(<activity\b(?=[^>]*android:name="(?:\.MainActivity|com\.rsm\.poplegends\.MainActivity)")[^>]*)(>)'
    def portrait(match):
        entry = match[1]
        if re.search(r'android:screenOrientation="[^"]*"', entry):
            entry = re.sub(r'android:screenOrientation="[^"]*"', 'android:screenOrientation="portrait"', entry)
        else:
            entry += ' android:screenOrientation="portrait"'
        return entry + match[2]
    text, count = re.subn(pattern, portrait, text)
    require(count == 1, "Main activity not uniquely identified")
    manifest.write_text(text)
    icon = Image.open(ROOT / "store-icon.png").convert("RGB")
    require(icon.size == (1024, 1024), "Approved icon size mismatch")
    res = ROOT / "android/app/src/main/res"
    # Replace template raster launcher assets at their existing sizes.
    for name in ("ic_launcher.png", "ic_launcher_round.png", "ic_launcher_foreground.png"):
        paths = sorted(res.glob("mipmap-*/" + name))
        require(len(paths) >= 5, "Missing generated launcher density assets: " + name)
        for path in paths:
            with Image.open(path) as old:
                w, h = old.size
            if name.endswith("_foreground.png"):
                art = Image.new("RGBA", (w, h), (26, 24, 59, 255))
                # Keep the important artwork within the adaptive icon safe zone.
                side = round(min(w, h) * 0.61)
                art.paste(icon.resize((side, side), Image.Resampling.LANCZOS), ((w-side)//2, (h-side)//2))
            else:
                art = icon.resize((w, h), Image.Resampling.LANCZOS)
            art.save(path)
    listing = pathlib.Path("listing-preview")
    listing.mkdir(exist_ok=True)
    icon.resize((512, 512), Image.Resampling.LANCZOS).save(listing / "app-icon-512.png")
    # Existing approved game key art, not fabricated gameplay screenshots.
    keyart = Image.open(ROOT / "public/art/painted/key-art.webp").convert("RGB")
    ImageOps.fit(keyart, (1024, 500), Image.Resampling.LANCZOS).save(listing / "feature-graphic-1024x500.png")
    meta = json.loads((ROOT / "docs/app-store/en-US.json").read_text())
    short = "Bank shots, unlock magical powers and battle guardians in a bubble shooter RPG."
    require(len(short) <= 80 and len(meta["description"]) <= 4000, "Listing length")
    (listing / "listing-en-US.json").write_text(json.dumps({
        "title": "Pop Legends", "shortDescription": short,
        "fullDescription": meta["description"], "category": "Puzzle",
        "price": "Free", "containsAds": False, "inAppPurchases": r.get("full_game") is True,
        "releaseNotes": "First Android test build: Pop Camp, hero progression, guardian counterplay and improved bubble shooting.",
        "privacyPolicy": "https://github.com/killjoy00/Poplegends/blob/main/PRIVACY.md",
        "privacyPolicyStatus": "Android wording and public availability must be verified before submission",
        "screenshotsStatus": "Browser gameplay captures are review candidates; verify on Android before publishing",
    }, indent=2) + "\n")

def verify_manifest(root, r):
    require(root.get("package") == PKG, "Compiled package mismatch")
    require(root.get(NS + "versionName") == r["version_name"], "Compiled version name mismatch")
    require(root.get(NS + "versionCode") == str(r["version_code"]), "Compiled version code mismatch")
    sdk = root.find("uses-sdk")
    require(sdk is not None and int(sdk.get(NS + "targetSdkVersion", "0")) >= 36, "Target SDK below 36")
    app = root.find("application")
    require(app is not None and app.get(NS + "debuggable", "false") == "false", "Release is debuggable")
    require(app.get(NS + "usesCleartextTraffic", "false") == "false", "Cleartext enabled")
    main = [a for a in app.findall("activity")
            if a.get(NS + "name", "") in (".MainActivity", PKG + ".MainActivity", "MainActivity")]
    observed = [(a.get(NS + "name"), a.get(NS + "screenOrientation")) for a in main]
    # AAPT encodes portrait as enum integer 1; bundletool may print the compiled
    # value numerically rather than recover the original symbolic string.
    orientation = main[0].get(NS + "screenOrientation", "") if len(main) == 1 else ""
    numeric_portrait = bool(re.fullmatch(r"1|0[xX]0*1", orientation))
    require(len(main) == 1 and (orientation == "portrait" or numeric_portrait),
            "Main activity orientation mismatch: " + repr(observed))
    print("Compiled MainActivity portrait orientation verified:", repr(orientation))
    permissions = {p.get(NS + "name") for p in root if p.tag.startswith("uses-permission")}
    allowed = {"android.permission.INTERNET", "android.permission.VIBRATE",
               "android.permission.ACCESS_NETWORK_STATE", PKG + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"}
    if r.get("full_game") is True:
        require("com.android.vending.BILLING" in permissions, "The full game needs Google Play billing")
        allowed.add("com.android.vending.BILLING")
    require(permissions <= allowed, "Unexpected manifest permissions: " + str(sorted(permissions - allowed)))

def verify_offline_commerce(commerce, *, ads_removed=False):
    require(b"configured=false" in commerce, "Commerce must remain disabled")
    if ads_removed:
        require(re.search(rb"(?m)^export const configured=false;$", commerce) and
                not re.search(rb"adsConfigured|rewardAd|privacyOptions|AdMob|admob", commerce),
                "Release must omit rewarded-ad interfaces and keep commerce disabled")
    else:
        require(b"adsConfigured=false" in commerce, "Legacy offline ads must remain disabled")


def verify_full_game(names, services):
    """A build that sells the full game: Google Play billing only, no ads or retired store code."""
    require("base/assets/public/commerce.mjs" not in names, "The retired store code is still packaged")
    require(b'"com.rsm.poplegends.fullgame"' in services and b'registerPlugin("PopNative")' in services,
            "The full game purchase is not packaged")
    require(not re.search(rb"(?i)adsConfigured|rewardAd|admob|revenuecat", services), "Unexpected ad or store code")


def verify_assets(z, dist, *, ads_removed=False, full_game=False):
    prefix = "base/assets/public/"
    names = set(z.namelist())
    files = [p for p in dist.rglob("*") if p.is_file()]
    require(len(files) >= 50, "Incomplete offline distribution")
    for p in files:
        member = prefix + p.relative_to(dist).as_posix()
        require(member in names and z.read(member) == p.read_bytes(), "Missing or changed asset: " + member)
    html = z.read(prefix + "index.html")
    require(html.count(b'<meta name="pop-intro-preview" content="3">') == 1
            and b'<meta name="pop-intro-preview" content="2">' not in html,
            "Packaged introduction must default to v3")
    if full_game:
        verify_full_game(names, z.read(prefix + "services.mjs"))
    else:
        verify_offline_commerce(z.read(prefix + "commerce.mjs"), ads_removed=ads_removed)
    require(not any(re.search(r"/lib/[^/]+/[^/]+\.so$", n) for n in names),
            "Unexpected native libraries: require separate 16 KB page alignment and ABI verification")

def verify(aab, manifest):
    r = request()
    verify_manifest(ET.parse(manifest).getroot(), r)
    with zipfile.ZipFile(aab) as z:
        require("base/assets/public/privacy.mjs" in z.namelist(), "Missing offline policy")
        verify_assets(z, ROOT / "dist", ads_removed=r.get("ads_removed") is True,
                      full_game=r.get("full_game") is True)
    print("Verified compiled release identity, API 36+, permissions, portrait and every offline asset.")

def receipt(aab):
    r = request()
    p = pathlib.Path(aab)
    p.with_name("build-receipt.json").write_text(json.dumps({
        **r, "artifact": p.name, "bytes": p.stat().st_size,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        "signature_verified": True, "play_key_registration_verified": False,
        "play_upload": False, "review_submitted": False, "public": False,
        "next": "Pre-upload build receipt only; consult separate Play readback evidence.",
    }, indent=2) + "\n")

def play_api(method, path, data=None):
    base = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/" + PKG
    req = urllib.request.Request(base + path, method=method, data=data,
        headers={"Authorization": "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"],
                 "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            body = response.read(2_000_000)
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"Play {method} failed (HTTP {err.code}); verify app registration, permission and first-upload eligibility.") from None
    except (OSError, ValueError):
        raise RuntimeError("Play response unavailable; no blind retries.") from None

if __name__ == "__main__":
    {"approve": approve, "prepare": prepare, "verify": verify, "receipt": receipt}[sys.argv[1]](*sys.argv[2:])
