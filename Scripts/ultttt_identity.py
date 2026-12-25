"""Public names App Store Connect may show for com.killjoy00.ultttt.

The bundle ID and Apple ID identify the app. The name is a second check, so the
old and the proposed name are both accepted while a rename is in progress.
Google Play keeps the original name.
"""
ORIGINAL = "Ultimate Tic/Tac/Toe"
PROPOSED = "Ultimate Tic Tac Toe 2 Player"
APP_STORE_NAMES = (ORIGINAL, PROPOSED)


def is_app_store_name(name):
    return name in APP_STORE_NAMES
