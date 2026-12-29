# Google Play store readiness

Prepared for the Android package `com.rsm.eztrivia`. Re-check the linked Google Play guidance before production submission because policy wording and console fields can change.

## Main store listing

The listing text below is published from `.github/eztrivia-play-listing.json` by the `EZ Trivia Google Play listing` workflow. Change both together; a test compares them.

**App name** (26 of 30 characters)

    EZ Trivia: Daily Quiz Game

**Category**

    Game → Trivia

**Short description** (75 of 80 characters)

    Ten new questions every day, the same for everyone. Challenge your friends.

**Full description**

EZ Trivia makes it easy to play a quick round, test yourself in a favorite category, or settle a score with a friend.

Choose from 18 categories and three difficulty levels, or jump into Quick Play for a ten-question mix that ramps from Easy to Hard. Every answer includes a short explanation, so even a miss can teach you something.

Come back each day for the Daily Challenge and play the same ten-question set for that day. Build a streak, compare your score, and track your history.

Want a head-to-head round? Create a Friend Challenge and share the link or short code. Your friend gets the exact same questions and answer order.

Track question coverage, recent results, lifetime category points, and achievements. When Google Play Games is connected and Saved Games is available, EZ Trivia can synchronize private gameplay progress across your Android devices while also mirroring configured achievements and leaderboard scores. Core trivia play does not require a separate EZ Trivia account or a network connection.

EZ Trivia includes 5,001 questions across 18 categories, including history, science, sports, geography, entertainment, flags, and more.

Advertising is limited to a banner on the Play screen. A one-time Remove Ads purchase is available through Google Play.

This description assumes Google Play Games Saved Games is enabled and validated before production. If Saved Games is not enabled for the production PGS project, remove the cross-device progress-sync sentence before publishing the listing.

**Privacy policy**

    https://killjoy00.github.io/EZTrivia/privacy.html

**Support / website**

    https://killjoy00.github.io/EZTrivia/support.html

Google's current listing limits are 30 characters for the app name, 80 for the short description, and 4,000 for the full description:
https://support.google.com/googleplay/android-developer/answer/9859152

## Graphics and screenshots

Required assets:

- Play icon: 512 × 512 PNG, following Play icon requirements.
- Feature graphic: 1024 × 500 JPEG or 24-bit PNG with no alpha.
- At least two screenshots are required overall. For a game, target at least three portrait screenshots at 1080 × 1920 or higher so the listing is eligible for the richer recommendation formats.

`Android Play Store Images` captures six 1080 × 1920 screens from the real app, adds the same captions as the iPhone set and draws the 1024 × 500 feature graphic. It only makes files. `EZ Trivia Google Play listing` publishes them with the text, after the owner approves, and reads them back.

The Play Store basics workflow generates a deterministic 512 × 512 opaque RGB store icon from the shipped 1024 × 1024 app icon and publishes it together with the developer contact website/email. It independently re-reads Play after commit to verify all three values.

Phone screenshot sequence, the same as on the App Store:

1. **Challenge your friends**: a finished Friend Challenge, ready to share.
2. **A new quiz every day**: question 1 of today's Daily.
3. **Learn something new**: an answered question with its explanation.
4. **Keep your streak going**: a finished Daily with its grid, points and streak.
5. **Pick your category**: the category grid.
6. **Earn achievements**: the achievement list.

Use actual in-game UI. Do not put features in screenshots that are not present in the Android build. Keep the first three images focused on gameplay rather than Settings or purchase UI.

Current Google screenshot/feature-graphic requirements:
https://support.google.com/googleplay/android-developer/answer/9866151

## Live Play release audit

The reusable manual `Google Play release audit` workflow uses the existing Android Publisher service account and creates a disposable edit snapshot to inspect live Play state without committing release changes. It archives a non-secret JSON report for release evidence.

The September 15, 2026 audit established:

- accepted bundle count: **1**;
- highest accepted `versionCode`: **2**;
- Internal track: one completed release containing **versionCode 2**;
- Production track: **0 releases**;
- en-US listing: one locale, title `EZ Trivia` (since replaced, see above), expected short description, and a populated full description;
- developer contact website: `https://killjoy00.github.io/EZTrivia/support.html`;
- developer contact email: `gamingforwardllc@gmail.com` (changed in this repository after the audit; the live Play value changes when `Sync Play Store basics` is run);
- Play assets: **1 store icon, 1 feature graphic, 5 phone screenshots**;
- Remove Ads: **ACTIVE**, US price **$0.99**, available in **173 regions** in the API audit;
- public privacy policy, support page, `app-ads.txt`, and Digital Asset Links all returned HTTP **200**;
- Play's tester endpoint reported zero Google Groups, which does **not** prove there are no testers because that API does not expose Play Console email-list membership.

The country-availability endpoints were not reliable enough to treat as authoritative in this audit: Internal returned HTTP 400 and Production returned HTTP 204. Confirm final Production country/device availability in Play Console before launch rather than inferring it from those responses.

## App content declarations

### Ads

**Contains ads: Yes.**

The production build has a banner on the top-level Play screen when UMP allows an ad request and the player does not own Remove Ads. Do not mark the app ad-free merely because a user can buy the Remove Ads entitlement.

### App access / Sign-in details

Core gameplay does not require a separate EZ Trivia login, membership, subscription, or developer-issued account. Google Play Games is optional platform authentication for achievements, leaderboards, and Saved Games progress sync; it is not a gate on the game.

That does **not** mean the Play review form can be left without access details. Google's current review requirements say that if any part of the app is restricted by authentication—including another-account flows such as **Sign in with Google**—the developer must provide reusable review access information.

Before final Production submission:

- complete PGS runtime testing and publish the PGS project;
- create a dedicated non-personal Google account / Play Games profile for Google Play review;
- verify it can use EZ Trivia achievements, leaderboards, and Saved Games;
- enter the account plus clear English instructions under **Play Console → App content → Sign-in details**;
- keep those credentials out of GitHub, source files, CI logs, and chat.

Reviewer instructions should say that core trivia needs no EZ Trivia account, and that optional Play Games features use the supplied Google account. If automatic authentication does not complete, use **Settings → Google Play Games → Connect Google Play Games**.

While PGS is still unpublished, any review/test account must additionally be allowlisted for PGS or covered by an enabled testing track. The preferred final-review order is to publish PGS first so the reviewer tests the public PGS configuration.

See `android/PRODUCTION_RELEASE.md` for the PGS publication guard and review-order details.

### Advertising ID

**Uses advertising ID: Yes.**

Android CI verifies that the packaged release APK contains `com.google.android.gms.permission.AD_ID`, contributed by Google Mobile Ads 25.4.0. The declaration supported by the current SDK behavior is:

- Advertising or marketing;
- Analytics;
- Fraud prevention, security, and compliance.

Do not mark Advertising ID as unused merely because the permission is supplied by the SDK's merged manifest rather than written directly in EZ Trivia's source manifest.

### Target audience

The product and privacy policy do not position EZ Trivia as a children's app. The current Android monetization path contains Advertising ID and does not implement a neutral age screen. Google notes that the 13–15 and 16–17 target groups may still be considered children in some locales, and apps that target children have additional Families/AAID/ads requirements.

Therefore do not select any under-18 target group merely to broaden distribution. If the intended product audience is adults, **18 and over** is the clean declaration for the current technical design. If the product is intentionally meant to target teens, treat that as an engineering/compliance change first: design the appropriate age handling and Families-compatible advertising/data behavior, then revisit this declaration.

Selecting 18+ as the target audience is separate from enabling Google's optional **Restrict Minor Access** feature; only enable that additional restriction if the product decision is to block known minors from access.

### Content rating

Use the reviewed evidence in `android/CONTENT_RATING.md`, generated from the complete shipped 2,341-question catalog. The current evidence does **not** support a blanket all-No questionnaire: it includes text/referred-to violence, a non-detailed drug reference, factual alcohol references, a non-detailed sex reference, and a textual nude-art reference. It does not contain visual/interactive violence, detailed sexual activity, drug mechanics, gambling/cash payouts, or native freeform UGC exchange.

### News / health / government / financial / dating categories

Not applicable to the product as currently implemented. EZ Trivia is a general-knowledge trivia game.

## Data safety — submitted

The Google Play Data safety declaration was submitted programmatically through the Android Publisher v3 `applications.dataSafety` endpoint and accepted with HTTP 204 in workflow run `34893523302` on September 14, 2026 UTC. The declaration is generated from Google's CSV format and archived as a workflow artifact for release evidence.

The submitted global/account answers are:

- User data is collected/shared: **Yes**.
- All declared collected data is encrypted in transit: **Yes**.
- EZ Trivia account creation: **None**. The app does not operate a developer-run account system.
- Outside-app account login into an EZ Trivia account: **No**. Optional Google Play Games authentication is a Google platform profile, not an EZ Trivia account.
- Developer-provided global data-deletion request mechanism: **No**. Local data and Google-managed data have separate controls; EZ Trivia does not operate one deletion endpoint covering all bundled SDK data.

The declaration includes these nine data types:

| Play Data safety type | Collected | Shared | Required / optional | Main reasons |
| --- | --- | --- | --- |
| Approximate location | Yes | Yes | Required for ad-supported path | App functionality, analytics, fraud/security, advertising |
| Page views and taps in app | Yes | Yes | Required for ad-supported path | Analytics, fraud/security, advertising |
| Diagnostics | Yes | Yes | Required for ad-supported path | App functionality, analytics, fraud/security, advertising |
| Device or other identifiers | Yes | Yes | Required for ad-supported path | App functionality, analytics, fraud/security, advertising |
| Name | Yes | Yes | Optional | Play Games functionality |
| Email address | Yes | Yes | Optional | Play Games functionality |
| Personal identifiers | Yes | Yes | Optional | Play Games functionality plus applicable Google SDK purposes |
| Other actions / gameplay activity | Yes | Yes | Optional | Play Games/Saved Games functionality, analytics, fraud/security |
| Purchase history | Yes | No | Optional | Remove Ads purchase functionality |

EZ Trivia does **not** declare payment-card/bank-account data, precise location, files/docs, messages, photos/videos, audio, contacts, calendar, or a first-party crash-log category. The app has no first-party analytics or crash-reporting SDK.

Google Mobile Ads SDK 25.4.0 is the reason the declaration includes approximate location, app interactions, diagnostics, and identifiers in the required ad-supported path. UMP gates ad requests where applicable, and the app stops requesting the banner after Remove Ads is owned. Optional Play Games features account for the Play Games identity and gameplay categories. Google Play Billing provides purchase ownership to the app but EZ Trivia does not receive payment credentials or operate a purchase backend.

The exact declaration, rationale, automation behavior, and future-review rules are recorded in `android/DATA_SAFETY.md`.

References:

- https://support.google.com/googleplay/android-developer/answer/10787469
- https://developers.google.com/admob/android/privacy/play-data-disclosure
- https://developers.google.com/android-publisher/api-ref/rest/v3/applications.dataSafety

## Release/compliance checklist

Before moving beyond Internal Testing:

- [ ] Create the Android EZ Trivia app in AdMob for package `com.rsm.eztrivia`.
- [ ] Create a production banner ad unit and configure AdMob Privacy & messaging.
- [ ] Add repository secrets `ANDROID_ADMOB_APP_ID` and `ANDROID_ADMOB_BANNER_ID`.
- [x] Create and activate Google Play one-time product `com.rsm.eztrivia.removeads` with its default purchase option and price.
- [ ] Enable **Saved Games** for the linked Google Play Games Services project.
- [ ] Install from a Play testing track on two Android devices using the same Play Games profile; make independent progress offline on both, reconnect, and verify histories, lifetime points, Daily/Friend one-attempt results, question progress, and round counters merge without duplication or loss.
- [ ] From a Play testing build, validate consent, banner display, purchase, pending purchase, restore, and entitlement revocation/refund behavior.
- [x] Publish the en-US Main store listing copy, developer contact website/email, 512 × 512 store icon, feature graphic, and real Android phone screenshots.
- [ ] Complete Ads, App access / Sign-in details, Advertising ID, Target audience, and Content rating forms.
- [ ] Create a dedicated reusable Google/Play Games reviewer account and enter it only in Play Console Sign-in details (not the repository).
- [x] Submit the Data safety declaration through the Android Publisher API and archive the accepted CSV.
- [x] Confirm the published privacy-policy and support URLs load publicly after the Data Safety-aligned privacy update.
- [ ] Publish Play Games Services after runtime validation, then rerun the automated audit and require 19/19 achievements + 17/17 leaderboards published.
- [x] Publish and verify root-domain Digital Asset Links for Friend Challenge links.
- [ ] Confirm final Production countries/regions and device availability in Play Console; the current Android Publisher country-availability endpoints are not reliable enough to use as proof.
- [ ] Run the signed Internal Testing release workflow with production AdMob secrets before any production promotion.

The project already targets API 36, which satisfies the Google Play target-API requirement in effect for new apps/updates beginning August 31, 2026.
