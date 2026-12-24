"""Release Pop Legends 1.0 (8) from internal testing to everyone on Google Play.

The purchase must be on sale first. The store description and Data safety answers
change to match this build.
"""
import json
import os
import sys

import configure_play_data_safety as form
import poplegends_play_v8 as play
from pop_recover import inventory, open_edit

API, require, PKG = play.API, play.require, play.PKG
CODES = play.PRIOR + ["8"]
LIVE = [("internal", "completed", ["8"]), ("production", "completed", ["7"])]
DONE = [("internal", "completed", ["8"]), ("production", "completed", ["8"])]
OLD_OPENING = "Aim, bank, pop and unleash legendary magic in Pop Legends"
PRIVACY = "https://github.com/killjoy00/Poplegends/blob/main/PRIVACY.md"

DESCRIPTION = """Pop Legends is a bubble shooter where every run builds a different set of powers. Match 3, cut the supports and drop whole clusters.

FREE TO START
Play Bloomwood, Frostpeak and the Daily Challenge for free. One purchase unlocks Cinderforge, Storm Isles, Void Citadel and Popocalypse. There are no ads.

CHOOSE A HERO
Play eight heroes, each with their own Power and Special. Collect powers and relics during an Adventure and combine them into stronger ones. Unlock companions, spells and launchers.

EXPLORE FIVE WORLDS
Play four stages in the first world and five in the others, with an upgrade after each. Choose your route, visit merchants and rescue sprites. Then beat one of ten Guardians by breaking its shields and its core. Play each hero’s story and earn costumes.

POPOCALYPSE
Survive endless waves while the rules change around you. Collect mutations and charge a Cataclysm to clear the board.

MORE WAYS TO PLAY
Learn the basics in a guided first Adventure, try a new Daily Challenge each day and look back at past runs in your Journal. Play offline without an account. Sign in to Google Play Games to save your progress and keep playing on your other Android devices. Adjust aiming, sound, music, haptics and visual effects."""

# From Google's lists of what Play Games Services collects and what each data type means:
# https://developer.android.com/games/pgs/data-collection
# Google keeps its own copy of the Play Games data, so that counts as shared. Players can
# skip signing in, but can't turn off the diagnostics Google collects.
APP, STATS = {form.APP_FUNCTIONALITY}, {form.ANALYTICS}
ANSWERS = {
    # data type: collected, shared, required, why collected, why shared
    "PSL_NAME": (True, True, False, APP, APP),
    "PSL_USER_ACCOUNT": (True, True, False, APP, APP),
    "PSL_OTHER_APP_ACTIVITY": (True, True, False, APP, APP),
    "PSL_USER_INTERACTION": (True, True, True, STATS, STATS),
    "PSL_PERFORMANCE_DIAGNOSTICS": (True, True, True, STATS, STATS),
    "PSL_PURCHASE_HISTORY": (True, False, False, APP, set()),
}


def safety_form():
    form.DECLARATIONS = ANSWERS  # Only in this process.
    rows, fields = form.fetch_template()
    form.apply_declaration(rows)
    form.validate(rows)
    index = form.index_rows(rows)
    # The privacy policy says how to delete the Play Games copy and how to contact support.
    index[("PSL_SUPPORT_DATA_DELETION_BY_USER", "DATA_DELETION_NO")][form.V] = ""
    form.select(index, "PSL_SUPPORT_DATA_DELETION_BY_USER", "DATA_DELETION_YES")
    index[("PSL_DATA_DELETION_URL", "")][form.V] = PRIVACY
    return form.render(rows, fields)


def releases(state):
    """Check every upload, then return the releases on each track."""
    bundles, tracks, apks = state
    codes = sorted(str(b["versionCode"]) for b in bundles.get("bundles", []))
    require(codes == CODES and not apks.get("apks"), "Unexpected uploads")
    return sorted((t["track"], r.get("status"), r.get("versionCodes"))
                  for t in tracks["tracks"] for r in t.get("releases", []))


def ready():
    for track, code in (("production", "7"), ("internal", "8")):
        state = play.lifecycle(track)
        print(track, json.dumps(state), flush=True)
        require(state == {"result": "ok", "releases": [{"state": "PUBLISHED", "codes": [code]}]},
                f"{track} doesn't have only code {code} published")
    product = play.read_product()
    require(product and play.check_product(product)[0] == "ACTIVE", "The purchase is not on sale")


def safety():
    ready()
    form.API_URL = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PKG}/dataSafety"
    form.PACKAGE_NAME = PKG
    form.submit(safety_form(), os.environ["GOOGLE_PLAY_ACCESS_TOKEN"])


def release():
    ready()
    path = open_edit()
    listing = path + "/listings/en-US"
    committing = False
    try:
        require(releases(inventory(path)) == LIVE, "Unexpected releases; nothing changed")
        before = API("GET", listing)
        text = before.get("fullDescription", "")
        require(text == DESCRIPTION or text.startswith(OLD_OPENING), "Someone rewrote the description; not replacing it")
        row = {"name": play.RELEASE_NAME, "versionCodes": ["8"], "status": "completed",
               "releaseNotes": [{"language": "en-US", "text": play.EXPECTED["release_notes"]}]}
        API("PUT", path + "/tracks/production", json.dumps({"track": "production", "releases": [row]}).encode())
        API("PATCH", listing, json.dumps({"fullDescription": DESCRIPTION}).encode())
        wanted = {**before, "fullDescription": DESCRIPTION}
        require(releases(inventory(path)) == DONE and API("GET", listing) == wanted, "Something else changed; not saved")
        API("POST", path + ":validate", b"")
        committing = True
        print("Sending 1.0 (8) to production", flush=True)
        API("POST", path + ":commit?changesNotSentForReview=false&changesInReviewBehavior=ERROR_IF_IN_REVIEW", b"")
    finally:
        if not committing:
            API("DELETE", path)
    check = open_edit()
    try:
        require(releases(inventory(check)) == DONE and API("GET", check + "/listings/en-US") == wanted,
                "Google's saved release doesn't match")
    finally:
        API("DELETE", check)
    print("VERIFIED Pop Legends 1.0 (8) sent to production:", json.dumps(play.lifecycle("production")), flush=True)


if __name__ == "__main__":
    {"ready": ready, "safety": safety, "release": release,
     "check": lambda: print(len(safety_form()), "bytes of Data safety answers"),
     "audit": lambda: print(json.dumps(play.lifecycle("production")))}[sys.argv[1]]()
