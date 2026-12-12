#!/bin/sh
# Runs the fit check inside the app itself, in the simulator, with no computer involved:
# builds the app, copies one real saved walk into it, starts a check and saves pictures of the home screen and the result.
cd "$(dirname "$0")/.." || exit 1
SIM=C463C65A-990B-4291-9F58-2103E289446F; OUT=tests/shots; mkdir -p $OUT; WALK=${WALK:-cap_20261208_011758}
xcodebuild -project WillItFit.xcodeproj -scheme WillItFit -destination "id=$SIM" -derivedDataPath /tmp/wif_sim CODE_SIGNING_ALLOWED=NO build > /tmp/wif_sim_build.log 2>&1 || { echo BUILD_FAILED; exit 1; }
xcrun simctl boot $SIM 2>/dev/null; xcrun simctl bootstatus $SIM > /dev/null 2>&1
xcrun simctl install $SIM /tmp/wif_sim/Build/Products/Debug-iphonesimulator/WillItFit.app
BID=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' /tmp/wif_sim/Build/Products/Debug-iphonesimulator/WillItFit.app/Info.plist)
xcrun simctl launch $SIM $BID > /dev/null; sleep 2; xcrun simctl terminate $SIM $BID
DATA=$(xcrun simctl get_app_container $SIM $BID data); DOC=$DATA/Documents
rm -rf "$DOC/captures/$WALK" "$DOC/resultpics/$WALK"; mkdir -p "$DOC/captures/$WALK"
for part in meta.json frames depth; do cp -R ../data/captures/$WALK/$part "$DOC/captures/$WALK/"; done
cp tests/seed_library.json "$DOC/library.json"
xcrun simctl ui $SIM appearance ${LOOK:-light}
xcrun simctl launch $SIM $BID -tab 0 -autoCheck 1 -engine phone -pickedItem a2 -pickedRoute $WALK -server "http://127.0.0.1:9" > /dev/null
sleep 4; xcrun simctl io $SIM screenshot $OUT/phone_during.png > /dev/null 2>&1
sleep ${WAIT:-40}; xcrun simctl io $SIM screenshot $OUT/phone_after.png > /dev/null 2>&1
xcrun simctl terminate $SIM $BID
xcrun simctl launch $SIM $BID -tab 0 -showResult 1 -engine phone -pickedItem a2 -pickedRoute $WALK -server "http://127.0.0.1:9" > /dev/null; sleep 6
xcrun simctl io $SIM screenshot $OUT/phone_result.png > /dev/null 2>&1; xcrun simctl terminate $SIM $BID
ls "$DOC/resultpics/$WALK" 2>/dev/null
echo PHONE_CHECK_DONE
