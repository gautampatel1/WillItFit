#!/bin/sh
# Runs one real check from the simulator against the WillItFit program on this Mac, reached by the Mac's name,
# then saves a picture of the home screen. Use after tests/sim_preview.sh has installed and seeded the app.
cd "$(dirname "$0")/.." || exit 1
SIM=C463C65A-990B-4291-9F58-2103E289446F; OUT=tests/shots; mkdir -p $OUT
BID=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' /tmp/wif_sim/Build/Products/Debug-iphonesimulator/WillItFit.app/Info.plist)
xcrun simctl terminate $SIM $BID 2>/dev/null
xcrun simctl launch $SIM $BID -tab 0 -autoCheck 1 -homeBottom 1 -pickedItem a2 -pickedRoute cap_20261208_011758 -server "http://$(scutil --get LocalHostName).local:8000" > /dev/null
sleep 12; xcrun simctl io $SIM screenshot $OUT/check_during.png > /dev/null 2>&1
sleep ${WAIT:-75}; xcrun simctl io $SIM screenshot $OUT/check_after.png > /dev/null 2>&1
xcrun simctl terminate $SIM $BID
echo CHECK_DONE
