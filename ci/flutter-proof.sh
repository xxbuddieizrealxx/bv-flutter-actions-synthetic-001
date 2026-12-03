#!/bin/bash
set -euo pipefail
cd /work
mkdir tmp project
cp -R /input/project/. project/
export TMPDIR=/work/tmp PUB_CACHE=/input/pub FLUTTER_ROOT=/input/flutter
export FLUTTER_ALREADY_LOCKED=true FLUTTER_SUPPRESS_ANALYTICS=true DART_SUPPRESS_ANALYTICS=true CI=true
cd project
dart=/input/flutter/bin/cache/dart-sdk/bin/dart
"$dart" pub get --offline --enforce-lockfile >/dev/null
"$dart" /input/flutter/bin/cache/flutter_tools.snapshot --no-version-check test \
  --no-pub --reporter expanded test/sqlite_child_test.dart >/dev/null
printf 'Flutter engine test: fixed SQLite commit/restart, child no-route and aggregate ENOSPC PASS\n'
