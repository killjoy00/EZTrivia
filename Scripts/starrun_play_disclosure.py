"""Star/Run's AdMob, Google Play Billing and optional backup disclosures."""
import os
import configure_ultttt_play_data_safety as form

# Same Android ad and nonconsumable purchase flows as Ultimate TTT. Use only
# the common CSV generator. Explicitly bind submission to Star/Run.
form.PACKAGE_NAME = "com.rsm.starrun"
form.API_URL = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/com.rsm.starrun/dataSafety"
form.DECLARATIONS = dict(form.COMMON_DECLARATIONS)
form.DECLARATIONS["PSL_OTHER_APP_ACTIVITY"] = (True, False, False, {form.APP_FUNCTIONALITY}, set())


def generate():
    rows, fields = form.fetch_template()
    form.ensure_current_account_rows(rows)
    form.apply_declaration(rows)
    form.validate(rows)
    return form.render(rows, fields)


if __name__ == "__main__":
    csv = generate()
    if os.getenv("CONFIRM_STARRUN_V18_PRODUCTION") == "true":
        form.submit(csv, os.environ["GOOGLE_PLAY_ACCESS_TOKEN"])
