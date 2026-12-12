#!/bin/sh
# Screenshots and one screen recording of the app for the presentation, all made in the simulator with three real walks
# and real answers worked out inside the app (no computer). Output: tests/demo/ (git-ignored with tests/shots).
cd "$(dirname "$0")/.." || exit 1
SIM=C463C65A-990B-4291-9F58-2103E289446F; OUT=tests/demo; mkdir -p $OUT; rm -f $OUT/*.png $OUT/*.mov
xcodebuild -project WillItFit.xcodeproj -scheme WillItFit -destination "id=$SIM" -derivedDataPath /tmp/wif_sim CODE_SIGNING_ALLOWED=NO build > /tmp/wif_sim_build.log 2>&1 || { echo BUILD_FAILED; exit 1; }
xcrun simctl boot $SIM 2>/dev/null; xcrun simctl bootstatus $SIM > /dev/null 2>&1
xcrun simctl status_bar $SIM override --time "9:41" --batteryState charged --batteryLevel 100 --wifiBars 3 --cellularBars 4 > /dev/null 2>&1
APP=/tmp/wif_sim/Build/Products/Debug-iphonesimulator/WillItFit.app
BID=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' $APP/Info.plist)
xcrun simctl uninstall $SIM $BID > /dev/null 2>&1; xcrun simctl install $SIM $APP
xcrun simctl launch $SIM $BID > /dev/null; sleep 2; xcrun simctl terminate $SIM $BID
DOC=$(xcrun simctl get_app_container $SIM $BID data)/Documents
for W in cap_20261208_011758 cap_20261208_123030 cap_20261208_124750; do
  mkdir -p "$DOC/captures/$W"; for part in meta.json frames depth; do cp -R ../data/captures/$W/$part "$DOC/captures/$W/"; done
done
/opt/anaconda3/bin/python tests/demo_seed.py "$DOC/library.json" normal
xcrun simctl ui $SIM appearance light
L() { xcrun simctl terminate $SIM $BID > /dev/null 2>&1; xcrun simctl launch $SIM $BID -engine phone -server http://127.0.0.1:9 "$@" > /dev/null; }
S() { xcrun simctl io $SIM screenshot $OUT/$1.png > /dev/null 2>&1; }
# home before anything is chosen, then with a choice
L -tab 0 -pickedItem "" -pickedRoute ""; sleep 4; S 01_home_empty
L -tab 0 -pickItem 1 -pickedItem "" -pickedRoute ""; sleep 4; S 02_pick_item
L -tab 0 -pickRoute 1 -pickedItem a2 -pickedRoute ""; sleep 4; S 03_pick_route
L -tab 0 -pickedItem a2 -pickedRoute cap_20261208_011758; sleep 4; S 04_home_ready
# a real check of the sofa, recorded
xcrun simctl io $SIM recordVideo --codec=h264 --force $OUT/check_sofa.mov > /dev/null 2>&1 &
REC=$!; sleep 2
L -tab 0 -autoCheck 1 -pickedItem a2 -pickedRoute cap_20261208_011758; sleep 3; S 05_checking
sleep 22; S 06_answer_sofa; sleep 2; kill -INT $REC; wait $REC 2>/dev/null
L -tab 0 -showResult 1 -pickedItem a2 -pickedRoute cap_20261208_011758; sleep 5; S 07_result_sofa_top
L -tab 0 -showResult 1 -resultAt middle -pickedItem a2 -pickedRoute cap_20261208_011758; sleep 5; S 08_result_sofa_middle
L -tab 0 -showResult 1 -resultAt bottom -pickedItem a2 -pickedRoute cap_20261208_011758; sleep 5; S 09_result_sofa_bottom
# more real answers for the history
L -tab 0 -autoCheck 1 -pickedItem a1 -pickedRoute cap_20261208_011758; sleep 25; S 10_answer_dresser
L -tab 0 -showResult 1 -pickedItem a1 -pickedRoute cap_20261208_011758; sleep 5; S 11_result_dresser_top
L -tab 0 -showResult 1 -resultAt middle -pickedItem a1 -pickedRoute cap_20261208_011758; sleep 5; S 12_result_dresser_middle
L -tab 0 -autoCheck 1 -pickedItem a4 -pickedRoute cap_20261208_123030; sleep 25; S 13_answer_tvbox
L -tab 0 -autoCheck 1 -pickedItem a3 -pickedRoute cap_20261208_124750; sleep 25; S 14_answer_fridge
L -tab 0 -showResult 1 -pickedItem a3 -pickedRoute cap_20261208_124750; sleep 5; S 15_result_fridge_top
# the other tabs and screens
L -tab 1; sleep 4; S 20_items
L -tab 1 -open itemEditor; sleep 4; S 21_item_editor
L -tab 2; sleep 4; S 22_places
L -tab 2 -open place; sleep 4; S 23_place_detail
L -tab 2 -open truck; sleep 4; S 24_truck
L -tab 4; sleep 4; S 25_history
L -tab 3; sleep 4; S 26_more
L -tab 3 -open howto; sleep 4; S 27_howto
L -tab 3 -open tips; sleep 4; S 28_tips
L -tab 3 -open account; sleep 4; S 29_account
L -tab 0 -shareTest 1 -pickedItem a1 -pickedRoute cap_20261208_011758; sleep 9; cp "$DOC/sharetest.jpg" $OUT/30_share.jpg 2>/dev/null
# dark mode
xcrun simctl ui $SIM appearance dark
L -tab 0 -pickedItem a2 -pickedRoute cap_20261208_011758; sleep 4; S 40_dark_home
L -tab 0 -showResult 1 -pickedItem a3 -pickedRoute cap_20261208_124750; sleep 5; S 41_dark_result
L -tab 4; sleep 4; S 42_dark_history
xcrun simctl ui $SIM appearance light
# first run
xcrun simctl terminate $SIM $BID; /opt/anaconda3/bin/python tests/demo_seed.py "$DOC/library.json" onboard
L -tab 0; sleep 4; S 50_onboarding
xcrun simctl terminate $SIM $BID; /opt/anaconda3/bin/python tests/demo_seed.py "$DOC/library.json" normal
cp "$DOC/last_check.txt" $OUT/last_check.txt 2>/dev/null
xcrun simctl status_bar $SIM clear > /dev/null 2>&1
ls $OUT; echo DEMO_DONE
