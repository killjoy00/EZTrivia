#!/usr/bin/env bash
# Readies the emulator for Google Play captures: a tidy status bar, and a density
# that fits a whole answer explanation on the 1080 x 1920 screen.
set -euo pipefail
adb shell wm density 380
adb shell settings put global sysui_demo_allowed 1
sleep 5
demo() { adb shell am broadcast -a com.android.systemui.demo -e command "$@" > /dev/null; }
demo enter
demo clock -e hhmm 0941
demo battery -e level 100 -e plugged false
demo network -e wifi show -e level 4 -e fully true
demo network -e mobile hide
demo notifications -e visible false
