#!/usr/bin/env bash
set -euo pipefail
pkg=com.rsm.underpressure
out="$RUNNER_TEMP/deep-trouble-android-qa"
mkdir -p "$out"
adb install -r "$RUNNER_TEMP/deep-trouble-smoke.apk"
adb logcat -c
adb shell am start -W -n "$pkg/.MainActivity" | tee "$out/launch.txt"
sleep 8
initial="$(adb shell pidof "$pkg" | tr -d '\r')"
test -n "$initial"
# Verify actual native WebView accessibility content, not just process startup.
ready() {
  for attempt in 1 2 3 4; do
    if adb shell uiautomator dump --compressed /sdcard/deep-trouble-window.xml >/dev/null 2>&1; then
      adb pull /sdcard/deep-trouble-window.xml "$out/$1.xml" >/dev/null
      if grep -Eiq 'Ready room|Ready to dive|under pressure' "$out/$1.xml"; then return 0; fi
    fi
    sleep 2
  done
  echo "::error::No ready-room accessibility text in native WebView"
  return 1
}
ready portrait
adb exec-out screencap -p > "$out/portrait.png"
adb shell settings put system accelerometer_rotation 0
for rotation in 1 0; do
  adb shell settings put system user_rotation "$rotation"
  sleep 4
  label="rotation-$rotation"
  ready "$label"
  adb exec-out screencap -p > "$out/$label.png"
done
final="$(adb shell pidof "$pkg" | tr -d '\r')"
test "$initial" = "$final"
adb logcat -d -v threadtime > "$RUNNER_TEMP/deep-trouble-logcat.txt"
if grep -Eq 'Process: com\.rsm\.underpressure|Unable to (instantiate|create|start).*com\.rsm\.underpressure' "$RUNNER_TEMP/deep-trouble-logcat.txt"; then
  echo "::error::Native Deep Trouble process failed"; exit 1
fi
# Only archive sanitized outcome and the test's screen/XML evidence, not the entire system log.
printf '%s\n' '{"ok":true,"scope":"universal APK derived from exact signed online AAB; temporary QA APK signing","nativeWebViewReadyRoom":true,"rotations":2,"processSurvived":true}' > "$out/receipt.json"
cat "$out/receipt.json"
