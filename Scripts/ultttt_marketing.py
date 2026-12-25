#!/usr/bin/env python3
"""Scope-limited metadata update. Never change binaries, submissions, or IAPs."""
import base64
import json
import os
from pathlib import Path
import re
import sys
import time

from ultttt_identity import is_app_store_name
REQUEST = Path(".github/ultttt-release-request.json")
APP = "6835609349"
BUNDLE = "com.killjoy00.ultttt"
NAME = "Ultimate Tic/Tac/Toe"
LOCALE = "en-US"
DRAFT = "1.0.1"
LIVE = "1.0"
SUBTITLE = "Tic tac toe with a twist"
PROMO = "Tic tac toe with a twist. Nine boards. One big win. Play a friend or challenge the computer, and make every move count."
EDITABLE = {"PREPARE_FOR_SUBMISSION"}
PUBLIC = {"READY_FOR_SALE", "READY_FOR_DISTRIBUTION"}

def check_request(r):
    expected = {"repository": "killjoy00/Ultttt", "bundleID": BUNDLE,
                "appName": NAME, "mode": "marketing", "version": DRAFT,
                "liveVersion": LIVE, "locale": LOCALE, "ownerApproved": True,
                "subtitle": SUBTITLE, "promotionalText": PROMO}
    if any(r.get(k) != v for k, v in expected.items()) or r.get("ownerApproved") is not True:
        raise RuntimeError("Not the approved metadata-only request")
    if not re.fullmatch(r"[a-f0-9]{40}", r.get("sha", "")):
        raise RuntimeError("Missing immutable source")
    if len(SUBTITLE) > 30 or len(PROMO) > 170:
        raise RuntimeError("Apple text limits")

def one(rows, predicate, label):
    matches = [x for x in rows if predicate(x)]
    if len(matches) != 1:
        raise RuntimeError("Expected one " + label + "; no automatic guess")
    return matches[0]

def attrs(record):
    return record.get("attributes", {})

def state(record):
    return attrs(record).get("appStoreState") or attrs(record).get("appVersionState") or attrs(record).get("state")

def choose_versions(versions):
    draft = one(versions, lambda v: attrs(v).get("platform") == "IOS" and
                attrs(v).get("versionString") == DRAFT and state(v) in EDITABLE,
                "editable iOS 1.0.1")
    live = one(versions, lambda v: attrs(v).get("platform") == "IOS" and
               attrs(v).get("versionString") == LIVE and state(v) in PUBLIC,
               "public iOS 1.0")
    return draft, live

def localization(rows):
    return one(rows, lambda r: attrs(r).get("locale") == LOCALE, "en-US localization")

def differences(record, desired):
    return {k: v for k, v in desired.items() if attrs(record).get(k) != v}

def self_test():
    import unittest
    class GuardTest(unittest.TestCase):
        def test_approval(self):
            current = json.loads(REQUEST.read_text())
            # Other preflight modes remain unaffected by the marketing tests.
            r = {"repository": "killjoy00/Ultttt", "bundleID": BUNDLE,
                 "appName": NAME, "mode": "marketing", "version": DRAFT,
                 "liveVersion": LIVE, "locale": LOCALE, "ownerApproved": True,
                 "subtitle": SUBTITLE, "promotionalText": PROMO, "sha": "a"*40}
            check_request(r)
            if current.get("mode") == "marketing":
                check_request(current)
            for key, bad in (("ownerApproved", False), ("version", "1.0"), ("bundleID", "other"), ("mode", "configure"), ("subtitle", "wrong")):
                with self.assertRaises(RuntimeError):
                    check_request(dict(r, **{key: bad}))
        def test_versions(self):
            def version(v, st, platform="IOS"):
                return {"attributes": {"versionString": v, "appStoreState": st, "platform": platform}}
            d, l = version(DRAFT, "PREPARE_FOR_SUBMISSION"), version(LIVE, "READY_FOR_SALE")
            self.assertEqual(choose_versions([l, d]), (d, l))
            for rows in ([l], [l, version(DRAFT, "WAITING_FOR_REVIEW")], [l, d, d], [l, version(DRAFT, "PREPARE_FOR_SUBMISSION", "MAC_OS")]):
                with self.assertRaises(RuntimeError): choose_versions(rows)
        def test_minimal_diff(self):
            row = {"attributes": {"locale": LOCALE, "subtitle": SUBTITLE, "description": "Keep", "promotionalText": "old"}}
            self.assertEqual(differences(row, {"subtitle": SUBTITLE, "promotionalText": PROMO}), {"promotionalText": PROMO})
            self.assertEqual(differences(row, {"subtitle": SUBTITLE}), {})
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GuardTest)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)

def main():
    request = json.loads(REQUEST.read_text())
    check_request(request)
    copy = json.loads(Path("ultttt/docs/app-store/en-US.json").read_text())
    if any(copy.get(k) != v for k, v in {"bundleID": BUNDLE, "appName": NAME, "version": DRAFT, "locale": LOCALE, "subtitle": SUBTITLE, "promotionalText": PROMO}.items()):
        raise RuntimeError("Pinned source copy does not match approved metadata")
    import jwt
    import requests
    raw = os.environ["ASC_KEY_P8"].replace("\r", "").strip()
    if "BEGIN PRIVATE KEY" not in raw:
        if "\\n" in raw:
            raw = raw.replace("\\n", "\n")
        else:
            try:
                decoded = base64.b64decode(raw).decode()
                if "BEGIN PRIVATE KEY" in decoded:
                    raw = decoded
            except (ValueError, UnicodeDecodeError):
                pass
    if "BEGIN PRIVATE KEY" not in raw:
        compact = "".join(raw.split())
        raw = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(compact[i:i+64] for i in range(0, len(compact), 64)) + "\n-----END PRIVATE KEY-----\n"
    now = int(time.time())
    token = jwt.encode({"iss": os.environ["ASC_ISSUER_ID"], "iat": now, "exp": now+600, "aud": "appstoreconnect-v1"}, raw, algorithm="ES256", headers={"kid": os.environ["ASC_KEY_ID"]})
    session = requests.Session()
    session.headers.update({"Authorization": "Bearer " + token, "Accept": "application/json"})
    root = "https://api.appstoreconnect.apple.com/v1"
    def call(method, path, params=None, payload=None):
        if method not in ("GET", "PATCH"):
            raise RuntimeError("Unexpected method")
        if method == "PATCH" and not re.fullmatch(r"/(?:appInfoLocalizations|appStoreVersionLocalizations)/[A-Za-z0-9-]+", path):
            raise RuntimeError("Mutation outside approved scope")
        response = session.request(method, root+path, params=params, json=payload, timeout=30)
        if not response.ok:
            raise RuntimeError(f"Apple {method} {path.split('/')[1]} HTTP {response.status_code}; do not retry writes blindly")
        return response.json()
    def rows(path, params=None):
        response = call("GET", path, params=params)
        if response.get("links", {}).get("next"):
            raise RuntimeError("Unexpected pagination; inspect before changing")
        return response["data"]
    app = one(rows("/apps", {"filter[bundleId]": BUNDLE, "limit": 5}),
              lambda a: a["id"] == APP and attrs(a).get("bundleId") == BUNDLE and is_app_store_name(attrs(a).get("name")),
              "Ultimate Tic/Tac/Toe app")
    draft, live = choose_versions(rows(f"/apps/{APP}/appStoreVersions", {"limit": 50}))
    info = one(rows(f"/apps/{APP}/appInfos", {"limit": 50}), lambda a: state(a) in EDITABLE,
               "editable app information")
    info_loc = localization(rows(f"/appInfos/{info['id']}/appInfoLocalizations", {"limit": 100}))
    draft_loc = localization(rows(f"/appStoreVersions/{draft['id']}/appStoreVersionLocalizations", {"limit": 100}))
    live_loc = localization(rows(f"/appStoreVersions/{live['id']}/appStoreVersionLocalizations", {"limit": 100}))
    plans = [
        ("draft subtitle", "appInfoLocalizations", info_loc, {"subtitle": SUBTITLE}),
        ("1.0.1 promotional text", "appStoreVersionLocalizations", draft_loc, {"promotionalText": PROMO}),
        ("1.0 live promotional text", "appStoreVersionLocalizations", live_loc, {"promotionalText": PROMO})
    ]
    for label, kind, record, desired in plans:
        changes = differences(record, desired)
        path = f"/{kind}/{record['id']}"
        if changes:
            call("PATCH", path, payload={"data": {"type": kind, "id": record["id"], "attributes": changes}})
        result = call("GET", path)["data"]
        if differences(result, desired):
            raise RuntimeError("Readback mismatch: " + label)
        print("VERIFIED", label, json.dumps(desired, ensure_ascii=False), flush=True)
    print("SUCCESS: approved copy verified. No app submission, build change, IAP or other store metadata changed.")

if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit("Unexpected arguments")
