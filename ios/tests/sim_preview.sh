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
xcrun simctl launch $SIM $BID -tab 0 -showResult 1 -pickedItem a1 -pickedRoute cap_20261208_011758 > /dev/null; sleep 5
xcrun simctl io $SIM screenshot $OUT/result.png > /dev/null 2>&1; xcrun simctl terminate $SIM $BID
xcrun simctl launch $SIM $BID -tab 0 -showHowTo 1 > /dev/null; sleep 5
xcrun simctl io $SIM screenshot $OUT/style.png > /dev/null 2>&1; xcrun simctl terminate $SIM $BID
xcrun simctl launch $SIM $BID -tab 0 -homeBottom 1 -pickedItem a1 -pickedRoute cap_20261208_011758 > /dev/null; sleep 5
xcrun simctl io $SIM screenshot $OUT/home_bottom.png > /dev/null 2>&1; xcrun simctl terminate $SIM $BID
for P in pickItem pickRoute; do
  xcrun simctl launch $SIM $BID -tab 0 -$P 1 -pickedItem a1 -pickedRoute cap_20261208_011758 > /dev/null; sleep 5
  xcrun simctl io $SIM screenshot $OUT/$P.png > /dev/null 2>&1; xcrun simctl terminate $SIM $BID
done
# the shareable picture, made from a real answer held by the WillItFit program on this Mac (if it is running)
/opt/anaconda3/bin/python - "$DOC/library.json" <<'PY'
import json, sys, urllib.request
cid = "cap_20261208_004607"
try:
    r = json.loads(urllib.request.urlopen("http://127.0.0.1:8000/api/capture/status?id=" + cid, timeout=5).read()).get("result")
    if r:
        d = json.load(open(sys.argv[1])); d["history"].insert(0, {"id": "real1", "date": 786900500, "routeId": cid, "routeName": "Hall to bedroom", "itemName": r["item"]["name"], "result": r})
        json.dump(d, open(sys.argv[1], "w"))
except Exception as e: print("no real answer:", e)
PY
xcrun simctl launch $SIM $BID -tab 0 -shareTest 1 -server http://127.0.0.1:8000 > /dev/null; sleep 9; cp "$DOC/sharetest.jpg" $OUT/sharetest.jpg 2>/dev/null; xcrun simctl terminate $SIM $BID
echo PREVIEW_DONE
