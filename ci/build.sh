#!/bin/bash
set -euo pipefail
cd /work
a=/input/archives
mkdir -p android/{platforms,build-tools,ndk,cmake} jdk pub/hosted/pub.dev pub/hosted-hashes/pub.dev tmp
export TMPDIR=/work/tmp JAVA_TOOL_OPTIONS=-Djava.io.tmpdir=/work/tmp
tar -xf "$a/jdk.tar.gz" -C jdk --strip-components=1
export JAVA_HOME=/work/jdk
export PATH="$JAVA_HOME/bin:/work/flutter/bin:/usr/bin:/bin"
java -version 2> java.txt
grep -F '21.0.13.1' java.txt
grep -F '+2' java.txt
grep -F 'Microsoft' java.txt
javac -version | grep -Fx 'javac 21.0.13.1'
test "$(uname -m)" = x86_64
tar -xf "$a/flutter_linux_3.38.7-stable.tar.xz"
grep -Fx 78fc3012e45889657f72359b005af7beac47ba3d flutter/bin/internal/engine.version
git -C flutter rev-parse HEAD | grep -Fx 3b62efc2a3da49882f43c372e0bc53daef7295a6
flutter/bin/cache/dart-sdk/bin/dart --version 2>&1 | grep -F '3.10.7'
unzip -q "$a/gradle-8.14-all.zip"
unzip -q "$a/platform-36_r02.zip" -d android/platforms
unzip -q "$a/build-tools_r35_linux.zip" -d android/build-tools
unzip -q "$a/android-ndk-r28c-linux.zip" -d android/ndk
unzip -q "$a/cmake-3.22.1-linux.zip" -d android/cmake/3.22.1
for pair in 'platforms/android-36' 'build-tools/35.0.0' 'ndk/28.2.13676358'; do
  if [[ ! -d android/$pair ]]; then
    parent=${pair%/*}
    candidates=(android/"$parent"/*)
    (( ${#candidates[@]} == 1 ))
    mv -- "${candidates[0]}" "android/$pair"
  fi
done
export ANDROID_HOME=/work/android ANDROID_SDK_ROOT=/work/android PUB_CACHE=/work/pub ANDROID_USER_HOME=/work/.android
export FLUTTER_ROOT=/work/flutter
export FLUTTER_SUPPRESS_ANALYTICS=true DART_SUPPRESS_ANALYTICS=true CI=true
mkdir -p pub/hosted/pub.dev
for archive in /input/pub/*.tar.gz; do
  name=$(basename "$archive" .tar.gz)
  mkdir "pub/hosted/pub.dev/$name"
  tar -xf "$archive" -C "pub/hosted/pub.dev/$name"
  sha256sum "$archive" | cut -d' ' -f1 > "pub/hosted-hashes/pub.dev/$name.sha256"
done
# Use the SDK tool and its pinned lock inside the offline boundary.
(cd /work/flutter/packages/flutter_tools &&
  /work/flutter/bin/cache/dart-sdk/bin/dart pub get --offline --enforce-lockfile >/dev/null)
 /work/flutter/bin/flutter --no-version-check --version >/dev/null
test -s /work/flutter/bin/cache/flutter_tools.snapshot
test -x /work/flutter/bin/cache/artifacts/engine/linux-x64/flutter_tester
unzip -q "$a/sqlite-amalgamation-3530100.zip"
sqlite=/work/sqlite-amalgamation-3530100
test "$(openssl dgst -sha3-256 "$sqlite/sqlite3.c" | awk '{print $NF}')" = 414432ae5719f6cdc485f3927e12c7ad107e2b8c6b434e5df2eadb5312bfabb5
mkdir sqlite-lib
cc -O2 -fPIC -c "$sqlite/sqlite3.c" -o sqlite-lib/sqlite3.o
ar rcs sqlite-lib/libsqlite3.a sqlite-lib/sqlite3.o
tar -xf "$a/Python-3.12.16.tar.xz"
(
  cd Python-3.12.16
  LIBSQLITE3_CFLAGS="-I$sqlite" LIBSQLITE3_LIBS="/work/sqlite-lib/libsqlite3.a" \
    ./configure --prefix=/input/python --with-ensurepip=no > /work/python-config.log 2>&1
  make -j"$(nproc)" > /work/python-build.log 2>&1
  make install DESTDIR=/work/runtime-install > /work/python-install.log 2>&1
)
mv runtime-install/input/python /work/python
cp -R /input/project /work/project
cd /work/project
test ! -e build && test ! -e android/.gradle
printf 'sdk.dir=/work/android\nflutter.sdk=/work/flutter\nflutter.versionName=1.0.0\nflutter.versionCode=1\n' > android/local.properties
/work/flutter/bin/cache/dart-sdk/bin/dart pub get --offline --enforce-lockfile > /work/pub.log 2>&1
export GRADLE_USER_HOME=/work/gradle-home
mkdir "$GRADLE_USER_HOME"
test ! -e "$ANDROID_USER_HOME/debug.keystore"
cd android
/work/gradle-8.14/bin/gradle -I /input/closure.gradle --offline --no-daemon --no-build-cache --rerun-tasks --console=plain :app:assembleDebug > /work/gradle.log 2>&1
for task in compileFlutterBuildDebug compileDebugKotlin packageDebug; do
  grep -Fx "> Task :app:$task" /work/gradle.log
done
for abi in armeabi-v7a arm64-v8a x86_64; do
  grep -Fx "> Task :app:buildCMakeDebug[$abi]" /work/gradle.log
done
test -s "$ANDROID_USER_HOME/debug.keystore"
apk=/work/project/build/app/outputs/apk/debug/app-debug.apk
signer=/work/android/build-tools/35.0.0/apksigner
"$signer" verify --print-certs "$apk" > /work/signer.txt
cert=$(sed -n 's/^Signer #1 certificate SHA-256 digest: //p' /work/signer.txt)
[[ "$cert" =~ ^[0-9a-f]{64}$ ]]
cp "$apk" /work/synthetic.apk
printf 'Flutter 3.38.7 / Dart 3.10.7; fresh offline APK; Flutter/Kotlin/CMake (three ABI)/package receipts passed\nsigner_sha256=%s\n' "$cert" > /work/build-receipt

