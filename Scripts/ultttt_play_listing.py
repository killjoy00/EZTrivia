#!/usr/bin/env python3
"""Read or change Ultimate Tic Tac Toe's Google Play name and short description.

"inspect" changes nothing. "apply" changes those two texts in the default language and reads them
back. The long description, pictures, video and releases are never touched. The category isn't in
Google's publishing API, so it has to be changed in Play Console.
"""
import json
import os
from pathlib import Path

PACKAGE = "com.killjoy00.ultttt"
BASE = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PACKAGE}/edits"
REQUEST = Path(".github/ultttt-play-listing-request.json")


def require(ok, message):
    if not ok:
        raise SystemExit("::error::" + message)


def check_request(r):
    require(r.get("packageName") == PACKAGE, "Wrong app")
    require(r.get("mode") in ("inspect", "apply"), "Unknown mode")
    require(r.get("ownerApproved") is True, "The owner has not approved this")
    require(0 < len(r.get("title", "")) <= 30, "The name must be 1 to 30 characters")
    require(0 < len(r.get("shortDescription", "")) <= 80, "The short description must be 1 to 80 characters")


def call(session, method, path, action, **options):
    response = session.request(method, BASE + path, timeout=60, **options)
    require(response.ok, f"{action}: HTTP {response.status_code}: {response.text[:600]}")
    return response.json() if response.content else {}


def read(session, edit):
    language = call(session, "GET", f"/{edit}/details", "Read details")["defaultLanguage"]
    listings = call(session, "GET", f"/{edit}/listings", "Read listings").get("listings", [])
    return language, {row["language"]: row for row in listings}


def run(session, request):
    wanted = {k: request[k] for k in ("title", "shortDescription")}
    edit = call(session, "POST", "", "Open edit", json={})["id"]
    committed = False
    try:
        language, before = read(session, edit)
        for name, row in before.items():
            print("Now", name, json.dumps({k: row.get(k) for k in wanted}, ensure_ascii=False))
        for kind in ("featureGraphic", "phoneScreenshots"):
            images = call(session, "GET", f"/{edit}/listings/{language}/{kind}", "Read " + kind).get("images", [])
            print(kind, [image["url"] for image in images])
        require(language in before, "The default language has no listing")
        if request["mode"] == "inspect":
            print("Inspect only: nothing was changed.")
            return
        if all(before[language].get(k) == v for k, v in wanted.items()):
            print("Google Play already has this text.")
            return
        call(session, "PATCH", f"/{edit}/listings/{language}", "Change listing", json=wanted)
        call(session, "POST", f"/{edit}:validate", "Validate", json={})
        # Stop rather than cancel anything Google is already reviewing.
        call(session, "POST", f"/{edit}:commit", "Commit", json={},
             params={"changesInReviewBehavior": "ERROR_IF_IN_REVIEW"})
        committed = True
    finally:
        if not committed:
            session.delete(f"{BASE}/{edit}", timeout=30)
    check = call(session, "POST", "", "Open readback", json={})["id"]
    try:
        _, after = read(session, check)
    finally:
        session.delete(f"{BASE}/{check}", timeout=30)
    expected = {**before, language: {**before[language], **wanted}}
    require(after == expected, "Google Play's text does not match after saving")
    print("VERIFIED", language, json.dumps(wanted, ensure_ascii=False), "Google may still review it before it shows.")


def main():
    request = json.loads(REQUEST.read_text())
    check_request(request)
    import requests
    session = requests.Session()
    session.headers["Authorization"] = "Bearer " + os.environ["GOOGLE_PLAY_ACCESS_TOKEN"]
    run(session, request)


if __name__ == "__main__":
    main()
