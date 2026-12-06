#!/usr/bin/env bash
set -euo pipefail
pkg=com.rsm.underpressure
out="$RUNNER_TEMP/deep-trouble-ios-qa"
mkdir -p "$out"
app="$PWD/ios-build/Build/Products/Debug-iphonesimulator/App.app"
test -f "$app/Info.plist"
test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Info.plist")" = "$pkg"
cmp dist/runtime-config.js "$app/public/runtime-config.js"
grep -Fq 'https://deep-trouble-multiplayer.killjoy00.workers.dev' "$app/public/runtime-config.js"
udid="$(xcrun simctl list devices available -j | python3 -c 'import json,sys; d=json.load(sys.stdin)["devices"]; phones=[(k,x) for k,v in d.items() for x in v if x.get("isAvailable") and x["name"].startswith("iPhone")]; assert phones,"No iPhone simulator"; phones.sort(key=lambda v:(v[0],v[1]["state"]=="Booted"),reverse=True); print(phones[0][1]["udid"])')"
xcrun simctl boot "$udid" 2>/dev/null || true
xcrun simctl bootstatus "$udid" -b
xcrun simctl status_bar "$udid" override --time "9:41" --dataNetwork wifi --wifiMode active --wifiBars 3 --cellularMode active --cellularBars 4 --batteryState unplugged --batteryLevel 100
xcrun simctl install "$udid" "$app"
launch="$(xcrun simctl launch --terminate-running-process "$udid" "$pkg")"
pid="$(printf '%s' "$launch" | awk -F ': ' '{print $2}')"
[[ "$pid" =~ ^[0-9]+$ ]]
sleep 8
kill -0 "$pid"
xcrun simctl io "$udid" screenshot "$out/portrait.png"
sleep 4
kill -0 "$pid"
printf '%s\n' '{"ok":true,"scope":"native iPhone simulator build from exact signed candidate source; no IPA install","processSurvived":true,"onlineRuntimeConfigVerified":true,"screenshotCaptured":true,"touchAcceptance":false}' > "$out/receipt.json"
cat "$out/receipt.json"
