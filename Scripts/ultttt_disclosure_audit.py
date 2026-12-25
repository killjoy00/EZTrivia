#!/usr/bin/env python3
"""Audit the exact Ultttt Apple listing; only repair verified, editable disclosure metadata.
Privacy nutrition-label endpoints are probed read-only; never infer collection from SDK defaults.
"""
import json
import os
import pathlib
import time
import jwt
import requests

APP_ID = "6835609349"
BUNDLE = "com.killjoy00.ultttt"
ROOT = "https://killjoy00.github.io/Ultttt/"
POLICY = ROOT + "privacy/"
CHOICES = ROOT + "privacy-choices/"
SUPPORT = ROOT + "support/"
NOTES = "Updated banner advertising and added access to advertising privacy choices where required."
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED"}
key_id = os.environ["ASC_KEY_ID"]
now = int(time.time())
token = jwt.encode({"iss": os.environ["ASC_ISSUER_ID"], "iat": now, "exp": now+600, "aud": "appstoreconnect-v1"},
                   pathlib.Path(os.environ["ASC_KEY_PATH"]).read_text(), algorithm="ES256", headers={"kid": key_id})
s = requests.Session()
s.headers["Authorization"] = "Bearer " + token
BASE = "https://api.appstoreconnect.apple.com/v1"

def api(method, path, params=None, payload=None, optional=False):
    r = s.request(method, BASE + path, params=params, json=payload, timeout=30)
    if not r.ok:
        print(method, path, "HTTP", r.status_code)
        if optional: return None
        r.raise_for_status()
    return r.json() if r.content else {}

def get(path, params=None, optional=False):
    return api("GET", path, params=params, optional=optional)

def rows(path, params=None):
    return get(path, params=params)["data"]

def report(label, attrs, keys):
    print(label, json.dumps({k: attrs.get(k) for k in keys}, sort_keys=True))

def repair(kind, record, expected):
    attrs = record["attributes"]
    changes = {k:v for k,v in expected.items() if attrs.get(k)!=v}
    if not changes:
        print("Already correct", kind, list(expected))
        return
    path = "/" + kind + "/" + record["id"]
    updated = api("PATCH", path, payload={"data":{"type":kind,"id":record["id"],"attributes":changes}}, optional=True)
    if updated is None:
        print("Manual change required", kind, changes)
        return
    after = get(path)["data"]["attributes"]
    if any(after.get(k)!=v for k,v in expected.items()):
        raise RuntimeError("Metadata readback mismatch " + kind)
    print("Verified updated", kind, list(changes))

apps = rows("/apps", {"filter[bundleId]":BUNDLE,"limit":5})
from ultttt_identity import is_app_store_name
assert len(apps)==1 and apps[0]["id"]==APP_ID and is_app_store_name(apps[0]["attributes"]["name"])
print("Verified exact app", APP_ID, BUNDLE)
# Do not replace a URL until the intended public page is accessible.
urls_ok = True
for url in (ROOT, POLICY, CHOICES, SUPPORT):
    try:
        r = requests.get(url, timeout=20)
        print("Public URL", r.status_code, url)
        urls_ok &= r.status_code==200 and "text/html" in r.headers.get("Content-Type","")
    except requests.RequestException:
        urls_ok=False
        print("Public URL check failed",url)

# Verify the public seller record separately from Apple's draft and Google verification.
try:
    ads = requests.get("https://killjoy00.github.io/app-ads.txt", headers={"User-Agent":"Google-adstxt"}, timeout=20)
    expected_line = "google.com, pub-1217971050094766, DIRECT, f08c47fec0942fa0"
    print("Public app-ads.txt", ads.status_code, "publisher line present", expected_line in ads.text.splitlines())
except requests.RequestException:
    print("Public app-ads.txt check failed")
builds = get("/builds", {"filter[app]":APP_ID,"limit":15,"sort":"-uploadedDate"}, optional=True)
if builds:
    for build in builds.get("data",[]):
        report("Apple build",build["attributes"],["version","processingState","uploadedDate","expired"])

infos = rows(f"/apps/{APP_ID}/appInfos", {"limit":30})
for info in infos:
    a = info["attributes"]
    state = a.get("appStoreState") or a.get("state")
    print("App info", state, "age rating",a.get("appStoreAgeRating"))
    locs = rows(f"/appInfos/{info['id']}/appInfoLocalizations", {"limit":50})
    for loc in locs:
        attrs=loc["attributes"]
        report("App privacy URLs",attrs,["locale","privacyPolicyUrl","privacyChoicesUrl"])
        if attrs.get("locale")=="en-US" and state in EDITABLE and urls_ok:
            repair("appInfoLocalizations",loc,{"privacyPolicyUrl":POLICY,"privacyChoicesUrl":CHOICES})
    rating = get(f"/appInfos/{info['id']}/ageRatingDeclaration",optional=True)
    if rating and rating.get("data"):
        rec=rating["data"]
        print("Age declaration", json.dumps(rec["attributes"],sort_keys=True))
        if state in EDITABLE and rec["attributes"].get("advertising") is not True:
            repair("ageRatingDeclarations",rec,{"advertising":True})

versions = rows(f"/apps/{APP_ID}/appStoreVersions", {"limit":30})
# Owner created 1.01 while the approved 1.0.1 TestFlight binary is queued.
# Correct only that exact editable draft, with no attached build or competing 1.0.1 record.
ios = [v for v in versions if v["attributes"].get("platform")=="IOS"]
mistyped = [v for v in ios if v["attributes"].get("versionString")=="1.01"]
if len(mistyped)==1 and not any(v["attributes"].get("versionString")=="1.0.1" for v in ios):
    draft=mistyped[0]
    state=draft["attributes"].get("appStoreState") or draft["attributes"].get("appVersionState")
    if state=="PREPARE_FOR_SUBMISSION":
        linked=get(f"/appStoreVersions/{draft['id']}/relationships/build",optional=True)
        if linked is not None and "data" in linked and linked["data"] is None:
            repair("appStoreVersions",draft,{"versionString":"1.0.1"})
            versions=rows(f"/apps/{APP_ID}/appStoreVersions", {"limit":30})
        else:
            print("Manual draft version correction required: unable to prove no attached build.")
found_draft=False
for ver in versions:
    a=ver["attributes"]
    if a.get("platform")!="IOS": continue
    state=a.get("appStoreState") or a.get("appVersionState")
    version=a.get("versionString")
    print("iOS version", version, state)
    if version == "1.01": print("Version mismatch: the prepared binary is 1.0.1, not 1.01; correct the draft version number before attaching the build.")
    if version not in ("1.0","1.0.1"): continue
    locs=rows(f"/appStoreVersions/{ver['id']}/appStoreVersionLocalizations",{"limit":50})
    for loc in locs:
        attrs=loc["attributes"]
        report("Version listing",attrs,["locale","supportUrl","marketingUrl","whatsNew"])
        if version=="1.0.1" and state in EDITABLE and attrs.get("locale")=="en-US":
            found_draft=True
            expected={"whatsNew":NOTES}
            if urls_ok: expected.update({"supportUrl":SUPPORT,"marketingUrl":ROOT})
            repair("appStoreVersionLocalizations",loc,expected)
if not found_draft: print("No editable 1.0.1 en-US listing; no version created or submitted.")
# Apple may not expose these historical privacy-label endpoints to public API keys.
# A 404/403 is not evidence of an empty label.
usage=get(f"/apps/{APP_ID}/appDataUsages", {"include":"category,grouping,purpose,dataProtection","limit":200},optional=True)
if usage is None:
    print("App Privacy nutrition label not accessible through API; manual review required.")
else:
    for item in usage.get("data",[]):
        print("Declared data usage",json.dumps(item.get("relationships",{}),sort_keys=True))
    if not usage.get("data"): print("API returned zero usage rows; confirm in App Store Connect.")
    state=get(f"/apps/{APP_ID}/appDataUsagesPublishState",optional=True)
    if state: print("Privacy publication state",json.dumps(state.get("data",{}).get("attributes",{})))
print("Audit complete. No nutrition label changes, new version creation, build submission or certificate revocation. Only the exact empty mistyped draft may be corrected.")
