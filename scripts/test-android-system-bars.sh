#!/usr/bin/env bash
# Request one class per Gradle invocation: some runner versions silently honor
# only the first entry of a comma-separated instrumentation argument.
set -euo pipefail
results=android/app/build/outputs/androidTest-results/connected
archive="${RUNNER_TEMP:-/tmp}/ez-android-instrumentation"
mkdir -p "$archive"
for simple in MainSystemBarInsetsTest DailySystemBarInsetsTest FriendSystemBarInsetsTest ScoresParityNavigationTest SettingsParityNavigationTest FriendGameplayLifecycleTest; do
  class="com.rsm.eztrivia.$simple"
  rm -rf "$results"
  if ! gradle -p android connectedDebugAndroidTest "-Pandroid.testInstrumentationRunnerArguments.class=$class" --stacktrace; then
    adb logcat -d -s EZFriendAcceptance:I AndroidRuntime:E ActivityTaskManager:W | tail -180 || true
    exit 1
  fi
  mkdir -p "$archive/$simple"
  cp -R "$results/." "$archive/$simple/"
  python3 - "$class" "$archive/$simple" <<'PY'
import pathlib
import sys
import xml.etree.ElementTree as ET

expected, directory = sys.argv[1:]
tests = [
    case
    for path in pathlib.Path(directory).rglob("*.xml")
    for case in ET.parse(path).getroot().iter("testcase")
]
matched = [case for case in tests if case.attrib.get("classname") == expected]
if not matched:
    raise SystemExit(f"No executed test case reported for {expected}")
if any(any(case.find(tag) is not None for tag in ("failure", "error", "skipped")) for case in matched):
    raise SystemExit(f"Failed or skipped test case for {expected}")
print(f"VERIFIED {expected}: {len(matched)} passing test case(s)")
PY
done
