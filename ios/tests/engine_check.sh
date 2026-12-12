#!/bin/sh
# Builds the phone's fit engine as a Mac command-line tool and runs it on the saved walks,
# so its answers can be put next to the computer's (data/captures/*/result.json).
cd "$(dirname "$0")/.." || exit 1
mkdir -p /tmp/wifcli && cp tests/engine_cli.swift /tmp/wifcli/main.swift
xcrun swiftc -O WillItFit/FitEngine.swift WillItFit/FitPictures.swift /tmp/wifcli/main.swift -o /tmp/wifengine || exit 1
C=../data/captures
/tmp/wifengine $C/cap_20261208_004607 40 40 50 /tmp/wifpics
/tmp/wifengine $C/cap_20261208_011758 208 89 84 /tmp/wifpics
/tmp/wifengine $C/cap_20261208_123030 160 96 25 /tmp/wifpics
/tmp/wifengine $C/cap_20261208_124750 200 200 100 /tmp/wifpics
/tmp/wifengine $C/cap_20261208_010754 160 50 96 /tmp/wifpics
/tmp/wifengine $C/cap_20261208_010004 30 20 10 /tmp/wifpics
echo ALLDONE
