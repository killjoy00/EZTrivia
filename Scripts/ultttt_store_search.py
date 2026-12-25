#!/usr/bin/env python3
"""Owner-approved en-US ASO only. Never change tracks, builds, pricing, or review submissions on Apple."""
import base64
import json
import os
import sys
import time

from ultttt_identity import is_app_store_name
APP = "6835609349"
PACKAGE = "com.killjoy00.ultttt"
NAME = "Ultimate Tic/Tac/Toe"
LOCALE = "en-US"
VERSION = "1.0.1"
SUBTITLE = "Nine-board logic & strategy"
KEYWORDS = "super,noughts and crosses,brain,puzzle,2 player,multiplayer,online,offline,abstract,ttt,cpu,tactics"
SHORT = "Tic tac toe with a twist. A nine-board strategy game vs AI or a friend."
INTRO = ("Tic tac toe, with a twist.\n\n"
         "Discover Ultimate Tic-Tac-Toe, also known as Super Tic-Tac-Toe, a nine-board variation of classic noughts and crosses. "
         "Combine logic, tactics and strategy in a challenging brain game that's easy to learn but difficult to master.\n\n"
         "Challenge the computer, play with a friend or sharpen your skills offline.")
OLD_INTRO = ("Nine boards. One big win.\n\nTic-tac-toe, with a twist. Every move sends your opponent to their next mini-board. "
             "Win three small boards in a row to take the whole game.")

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def attrs(row):
    return row.get("attributes", {})

def one(rows, predicate, label):
    matches = [x for x in rows if predicate(x)]
    require(len(matches) == 1, "Expected exactly one " + label)
    return matches[0]

def state(row):
    return attrs(row).get("appStoreState") or attrs(row).get("appVersionState") or attrs(row).get("state")

def delta(row, desired):
    return {k: v for k, v in desired.items() if row.get(k) != v}

def play_copy(row):
    require(row.get("title") == NAME and row.get("language") == LOCALE, "Wrong Play listing")
    old = row.get("fullDescription")
    require(isinstance(old, str) and old.strip(), "Missing existing Play description")
    if old.startswith(INTRO):
        full = old
    elif old.startswith(OLD_INTRO):
        # Preserve the original rules paragraph, all feature sections and monetization.
        full = INTRO + "\n\n" + old.split("\n\n", 1)[1].replace("Tic-tac-toe, with a twist. ", "", 1)
    else:
        # Never overwrite unfamiliar current product details with stale repository copy.
        full = INTRO + "\n\n" + old
    require(len(full) <= 4000, "Play full description would exceed 4000 characters")
    return {"shortDescription": SHORT, "fullDescription": full}

def validate():
    require(len(SUBTITLE) <= 30 and len(KEYWORDS.encode()) <= 100, "Apple field limit")
    require(all(len(x) > 2 for x in KEYWORDS.split(",")), "Apple keyword length")
    require(len(SHORT) <= 80, "Play short description limit")
    current = {"title": NAME, "language": LOCALE, "fullDescription": OLD_INTRO + "\n\nFEATURES\nCurrent feature and ad details", "video": "keep"}
    new = play_copy(current)
    require(new["fullDescription"].endswith("FEATURES\nCurrent feature and ad details"), "Lost original details")
    require(play_copy(dict(current, **new)) == new, "Play transformation must be idempotent")
    require(play_copy(dict(current, fullDescription="Different live feature copy"))["fullDescription"].endswith("Different live feature copy"), "Lost live copy")
    require(delta({"keywords": KEYWORDS}, {"keywords": KEYWORDS}) == {}, "No-op check")
    print("PASS: field limits, preserved live Android content, repeat-safe updates", flush=True)

def apple():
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
        raw = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(compact[i:i+64] for i in range(0,len(compact),64)) + "\n-----END PRIVATE KEY-----\n"
    now = int(time.time())
    token = jwt.encode({"iss":os.environ["ASC_ISSUER_ID"],"iat":now,"exp":now+600,"aud":"appstoreconnect-v1"}, raw, algorithm="ES256", headers={"kid":os.environ["ASC_KEY_ID"]})
    session = requests.Session()
    session.headers.update({"Authorization": "Bearer "+token, "Accept":"application/json"})
    root = "https://api.appstoreconnect.apple.com/v1"
    def call(method, path, params=None, payload=None):
        require(method in ("GET","PATCH"), "Unexpected Apple method")
        if method == "PATCH":
            require(path.split("/")[1] in ("appInfoLocalizations","appStoreVersionLocalizations"), "Unapproved Apple resource")
        r = session.request(method, root+path, params=params, json=payload, timeout=30)
        if not r.ok:
            # API errors are logged without request headers or credentials.
            try:
                errors = [{"code": e.get("code"), "detail": e.get("detail")} for e in r.json().get("errors", [])]
            except ValueError:
                errors = []
            raise RuntimeError(f"Apple {method} {path.split('/')[1]} HTTP {r.status_code}: {errors}")
        return r.json()
    def rows(path, params=None):
        response = call("GET",path,params)
        require(not response.get("links",{}).get("next"), "Unexpected Apple pagination")
        return response["data"]
    one(rows("/apps", {"filter[bundleId]":PACKAGE, "limit":5}), lambda a:a["id"]==APP and attrs(a).get("bundleId")==PACKAGE and is_app_store_name(attrs(a).get("name")), "Apple app")
    versions = rows(f"/apps/{APP}/appStoreVersions", {"limit":50})
    print("Apple iOS versions:", [(attrs(v).get("versionString"),state(v)) for v in versions if attrs(v).get("platform")=="IOS"])
    draft = one(versions, lambda v:attrs(v).get("platform")=="IOS" and attrs(v).get("versionString")==VERSION and state(v) in {"PREPARE_FOR_SUBMISSION","READY_FOR_REVIEW","DEVELOPER_REJECTED","METADATA_REJECTED","REJECTED"}, "editable iOS 1.0.1")
    info = one(rows(f"/apps/{APP}/appInfos",{"limit":50}), lambda a:state(a) in {"PREPARE_FOR_SUBMISSION","READY_FOR_REVIEW","DEVELOPER_REJECTED","METADATA_REJECTED","REJECTED"}, "editable app info")
    def loc(path):
        return one(rows(path,{"limit":100}),lambda r:attrs(r).get("locale")==LOCALE,"en-US localization")
    info_loc = loc(f"/appInfos/{info['id']}/appInfoLocalizations")
    version_loc = loc(f"/appStoreVersions/{draft['id']}/appStoreVersionLocalizations")
    require(is_app_store_name(attrs(info_loc).get("name")),"Unexpected localized Apple name")
    for kind,row,desired in (
        ("appInfoLocalizations",info_loc,{"subtitle":SUBTITLE}),
        ("appStoreVersionLocalizations",version_loc,{"keywords":KEYWORDS}),
    ):
        path = f"/{kind}/{row['id']}"
        changes = delta(attrs(row),desired)
        print("Apple before:", {k:attrs(row).get(k) for k in desired},flush=True)
        if changes:
            call("PATCH",path,payload={"data":{"type":kind,"id":row["id"],"attributes":changes}})
        after = attrs(call("GET",path)["data"])
        require(not delta(after,desired),"Apple readback mismatch")
        print("VERIFIED Apple 1.0.1 draft:",json.dumps(desired),flush=True)
    print("Apple metadata saved; no binary, live version, or review submission modified.",flush=True)

def play():
    import requests
    session = requests.Session()
    session.headers.update({"Authorization":"Bearer "+os.environ["PLAY_ACCESS_TOKEN"],"Accept":"application/json"})
    base = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PACKAGE}/edits"
    def call(method, path="", payload=None, params=None):
        r=session.request(method,base+path,json=payload,params=params,timeout=30)
        if not r.ok:
            try:
                detail=r.json().get("error",{}).get("message","")
            except ValueError:
                detail=""
            raise RuntimeError(f"Play {method} HTTP {r.status_code}: {detail}")
        return r.json() if r.content else {}
    edit=None
    try:
        edit=call("POST",payload={})["id"]
        path=f"/{edit}/listings/{LOCALE}"
        before=call("GET",path)
        desired=play_copy(before)
        changes=delta(before,desired)
        print("Play before:",json.dumps({k:before.get(k) for k in desired}),flush=True)
        if not changes:
            print("VERIFIED Play already has desired listing; no commit.",flush=True)
            return
        call("PATCH",path,payload=changes)
        after=call("GET",path)
        require(not delta(after,desired),"Play staged listing readback mismatch")
        require(after.get("title")==before.get("title") and after.get("video")==before.get("video"),"Unexpected Play title/video change")
        call("POST",f"/{edit}:validate",payload={})
        # Never override or combine an in-review release. Google may review the metadata-only change.
        committed=call("POST",f"/{edit}:commit",payload={},params={"changesInReviewBehavior":"ERROR_IF_IN_REVIEW"})
        require(bool(committed.get("id")),"Play commit not acknowledged")
        edit=None
        print("COMMITTED Play listing only:",json.dumps(desired),flush=True)
        # A fresh read-only edit verifies the committed listing; never commit it.
        edit=call("POST",payload={})["id"]
        saved=call("GET",f"/{edit}/listings/{LOCALE}")
        require(not delta(saved,desired),"Play committed listing readback mismatch")
        print("VERIFIED Play committed English listing; publication subject to review/managed publishing.",flush=True)
    finally:
        if edit:
            try:
                call("DELETE",f"/{edit}")
            except RuntimeError as e:
                print("Play cleanup:",str(e),flush=True)

if __name__=="__main__":
    validate()
    if sys.argv[1:]==["apple"]:
        apple()
    elif sys.argv[1:]==["play"]:
        play()
    else:
        require(sys.argv[1:]==["test"],"Unexpected command")
