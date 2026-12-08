#!/bin/sh
# Builds the app for the simulator, fills it with sample data and saves a picture of each tab into tests/shots/.
cd "$(dirname "$0")/.." || exit 1
SIM=C463C65A-990B-4291-9F58-2103E289446F; APP=com.gautampatel1.willitfit; OUT=tests/shots; mkdir -p $OUT
xcodebuild -project WillItFit.xcodeproj -scheme WillItFit -destination "id=$SIM" -derivedDataPath /tmp/wif_sim CODE_SIGNING_ALLOWED=NO build > /tmp/wif_sim_build.log 2>&1 || { echo BUILD_FAILED; exit 1; }
xcrun simctl boot $SIM 2>/dev/null; xcrun simctl bootstatus $SIM > /dev/null 2>&1
xcrun simctl install $SIM /tmp/wif_sim/Build/Products/Debug-iphonesimulator/WillItFit.app
BID=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' /tmp/wif_sim/Build/Products/Debug-iphonesimulator/WillItFit.app/Info.plist)
xcrun simctl launch $SIM $BID > /dev/null; sleep 2; xcrun simctl terminate $SIM $BID
DOC=$(xcrun simctl get_app_container $SIM $BID data)/Documents
mkdir -p "$DOC/captures/cap_20261208_011758/frames"; echo '{}' > "$DOC/captures/cap_20261208_011758/meta.json"; cp tests/seed_library.json "$DOC/library.json"
xcrun simctl ui $SIM appearance ${LOOK:-light}
for T in 0 1 2 4 3; do
  xcrun simctl launch $SIM $BID -tab $T -pickedItem a1 -pickedRoute cap_20261208_011758 > /dev/null; sleep 4
  xcrun simctl io $SIM screenshot $OUT/tab$T.png > /dev/null 2>&1; xcrun simctl terminate $SIM $BID
done
xcrun simctl launch $SIM $BID -tab 0 -shareTest 1 > /dev/null; sleep 5; cp "$DOC/sharetest.jpg" $OUT/sharetest.jpg 2>/dev/null; xcrun simctl terminate $SIM $BID
echo PREVIEW_DONE
