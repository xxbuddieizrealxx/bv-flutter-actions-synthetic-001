#!/bin/bash
set -euo pipefail
source /input/observe.sh
printf "done enter-unprivileged-chroot\n" >&4

obs_begin runtime-unprivileged-entry
cd /work
test "$(id -u)" = 65534
mkdir tmp project
obs_begin runtime-copy-project
cp -R /input/project/. project/
export TMPDIR=/work/tmp PUB_CACHE=/input/pub FLUTTER_ROOT=/input/flutter
export FLUTTER_ALREADY_LOCKED=true FLUTTER_SUPPRESS_ANALYTICS=true DART_SUPPRESS_ANALYTICS=true CI=true
cd project
dart=/input/flutter/bin/cache/dart-sdk/bin/dart
obs_begin runtime-resolve-pub-offline
"$dart" pub get --offline --enforce-lockfile >/dev/null
obs_begin flutter-child-proof
code=0
"$dart" /input/flutter/bin/cache/flutter_tools.snapshot --no-version-check test \
  --no-pub --reporter expanded test/sqlite_child_test.dart >/dev/null 4>&- || code=$?
if [[ -f /work/proof-steps ]]; then
  head -c 4096 /work/proof-steps >&4
fi
(( code == 0 )) || exit "$code"
obs_begin write-runtime-receipt
printf 'Flutter engine test: fixed SQLite commit/restart, child no-route and aggregate ENOSPC PASS\n'
