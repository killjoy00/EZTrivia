#!/usr/bin/env python3
"""Deep Trouble build-only guards. No store writes or credentials in receipts."""
import hashlib
import json
import os
import pathlib
import plistlib
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from portfolio_apple_status import api, token, rows

ROOT = pathlib.Path(".")
BUNDLE = "com.rsm.underpressure"
SKU = "underpressure-ios"
VERSION = "1.0"
LIVE_ORIGIN = "https://deep-trouble-multiplayer.killjoy00.workers.dev"
REQUEST = ROOT / ".github/deep-trouble-build-request.json"

def request():
    r = json.loads(REQUEST.read_text())
    expected = {"repository": "killjoy00/underpressure", "bundle": BUNDLE,
                "package": BUNDLE, "sku": SKU, "version": VERSION,
                "target": "build-only"}
    assert all(r[k] == v for k, v in expected.items())
    assert re.fullmatch(r"[0-9a-f]{40}", r["source_sha"])
    keys = set(expected) | {"source_sha", "network_mode"}
    if r["network_mode"] == "online":
        assert set(r) == keys | {"origin", "backend_sha"}
        assert r["origin"] == LIVE_ORIGIN
        assert re.fullmatch(r"[0-9a-f]{40}", r["backend_sha"])
    else:
        assert r["network_mode"] == "offline-practice" and set(r) == keys
    return r

def endpoint(r):
    return r["origin"] if r["network_mode"] == "online" else ""

def runtime_config(r):
    return ('export const nativeBuild=true;\nexport const onlineEndpoint=' +
            json.dumps(endpoint(r), separators=(",", ":")) + ';\n').encode()

def verify_pin(r, pin):
    assert r["network_mode"] == "online"
    assert pin["origin"] == r["origin"] and pin["source_sha"] == r["backend_sha"]
    assert re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", pin["deployment_version"])

def validate_backend():
    r = request()
    if r["network_mode"] == "online":
        verify_pin(r, json.loads((ROOT / "deep-trouble/edge/live-release.json").read_text()))
    print("Validated request network mode: " + r["network_mode"])

def check_runtime():
    assert (ROOT / "deep-trouble/dist/runtime-config.js").read_bytes() == runtime_config(request())


def build_number():
    n = 100000 + int(os.environ["GITHUB_RUN_NUMBER"]) * 100 + int(os.environ["GITHUB_RUN_ATTEMPT"])
    assert 0 < n < 2100000000
    return str(n)

def approve():
    r = request()
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write("sha=" + r["source_sha"] + "\n")
        f.write("version=" + VERSION + "\n")
        f.write("build=" + build_number() + "\n")
        f.write("origin=" + endpoint(r) + "\n")
        f.write("network_mode=" + r["network_mode"] + "\n")
        f.write("backend_sha=" + r.get("backend_sha", "") + "\n")

def preflight():
    # Apple: require exact bundle, SKU, editable version, and unallocated build.
    # Never print the Apple app ID, account identity or raw responses.
    try:
        get = api(token())
        apps = rows(get("/apps", {"filter[bundleId]": BUNDLE, "fields[apps]": "bundleId,sku", "limit": 5}))
        assert apps is not None
        matches = [a for a in apps if a["attributes"]["bundleId"] == BUNDLE and a["attributes"]["sku"] == SKU]
        assert len(matches) == 1
        ident = matches[0]["id"]
        assert re.fullmatch(r"[A-Za-z0-9_-]+", ident)
        versions = rows(get(f"/apps/{ident}/appStoreVersions", {"filter[platform]": "IOS", "limit": 50}))
        assert versions is not None
        assert any(a["attributes"]["versionString"] == VERSION and
                   a["attributes"].get("platform") == "IOS" and
                   (a["attributes"].get("appVersionState") or a["attributes"].get("appStoreState")) == "PREPARE_FOR_SUBMISSION"
                   for a in versions)
        builds = get("/builds", {"filter[app]": ident, "limit": 200, "fields[builds]": "version"})
        assert rows(builds) is not None and not builds.get("links", {}).get("next")
        # Fail closed for non-integer histories; this app has no recorded builds.
        previous = [int(a["attributes"]["version"]) for a in rows(builds)]
        assert int(os.environ["BUILD_NUMBER"]) > max(previous, default=0)
    except Exception:
        raise SystemExit("Apple exact identity, draft, or build-number check unavailable; refusing iOS signing") from None
    print("Verified exact Apple bundle/SKU, editable 1.0 and unused build number (GET only).")

def android_prepare():
    p = ROOT / "deep-trouble/android/app/build.gradle"
    s = p.read_text()
    assert re.search(r'applicationId\s+["\x27]com\.rsm\.underpressure["\x27]', s)
    s, n = re.subn(r"(?m)^(\s*versionCode\s+)\d+\s*$", lambda m: m[1] + os.environ["BUILD_NUMBER"], s)
    assert n == 1
    s, n = re.subn(r'(?m)^(\s*versionName\s+)["\x27][^"\x27]+["\x27]\s*$', lambda m: m[1] + '"' + VERSION + '"', s)
    assert n == 1
    p.write_text(s)

def verify_assets(z, prefix):
    expected = (ROOT / "deep-trouble/dist/runtime-config.js").read_bytes()
    assert expected == runtime_config(request())
    assert z.read(prefix + "runtime-config.js") == expected
    for name in ("index.html", "app.js", "scene.js", "match.mjs"):
        assert z.read(prefix + name) == (ROOT / "deep-trouble/dist" / name).read_bytes()

def receipt(path, platform, version_state):
    r = request()
    p = pathlib.Path(path)
    out = {"source_sha": r["source_sha"], "identity": BUNDLE, "version": VERSION,
           "build": os.environ["BUILD_NUMBER"], "platform": platform,
           "network_mode": r["network_mode"], "target": r["target"],
           "store_upload": False, "version_state": version_state,
           "origin": endpoint(r), "backend_sha": r.get("backend_sha"),
           "artifact": p.name, "bytes": p.stat().st_size,
           "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    p.with_name("build-receipt.json").write_text(json.dumps(out, indent=2) + "\n")
    print(f"{platform}: verified signed candidate {VERSION} ({out['build']}), {out['bytes']} bytes; no upload")

def android_verify(aab, manifest):
    root = ET.parse(manifest).getroot()
    ns = "{http://schemas.android.com/apk/res/android}"
    assert root.get("package") == BUNDLE
    assert root.get(ns + "versionName") == VERSION
    assert root.get(ns + "versionCode") == os.environ["BUILD_NUMBER"]
    assert int(root.find("uses-sdk").get(ns + "targetSdkVersion")) >= 36
    app = root.find("application")
    assert app is not None and app.get(ns + "debuggable", "false") == "false"
    with zipfile.ZipFile(aab) as z:
        verify_assets(z, "base/assets/public/")
    receipt(aab, "android", "provisional_play_allocator_not_verified")

def ios_verify(ipa):
    with zipfile.ZipFile(ipa) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n)]
        assert len(names) == 1
        prefix = names[0].removesuffix("Info.plist")
        d = plistlib.loads(z.read(names[0]))
        assert d["CFBundleIdentifier"] == BUNDLE
        assert d["CFBundleShortVersionString"] == VERSION
        assert d["CFBundleVersion"] == os.environ["BUILD_NUMBER"]
        assert d["CFBundleSupportedPlatforms"] == ["iPhoneOS"]
        assert prefix + "_CodeSignature/CodeResources" in z.namelist()
        assert prefix + "embedded.mobileprovision" in z.namelist()
        verify_assets(z, prefix + "public/")
    receipt(ipa, "ios", "apple_get_verified_not_reserved")

if __name__ == "__main__":
    commands = {"approve": approve, "preflight": preflight, "android-prepare": android_prepare,
                "android-verify": android_verify, "ios-verify": ios_verify,
                "validate-backend": validate_backend, "check-runtime": check_runtime}
    commands[sys.argv[1]](*sys.argv[2:])
