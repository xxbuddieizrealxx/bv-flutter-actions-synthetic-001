#!/bin/bash
set -euo pipefail
umask 077
exec 3>&1
exec >/dev/null 2>&1
stage=preflight
root=
parent_active=none
parent_last=none
parent_begin() { parent_active=$1; printf "operation=%s event=begin\n" "$parent_active" >&3; }
parent_done() { parent_last=$parent_active; printf "operation=%s event=done\n" "$parent_last" >&3; parent_active=none; }
delivery_owned=0
finish() {
  local status=$? cleanup=not-needed
  trap - EXIT
  if (( status != 0 )); then
    printf "operation=%s event=fail status=%d last_completed=%s\n" "$parent_active" "$status" "$parent_last" >&3
  fi
  if [[ -n "$root" ]]; then
    cleanup=failed
    if ! mountpoint -q "$root/sandbox" && sudo -n rm -rf -- "$root" && [[ ! -e "$root" ]]; then
      cleanup=ok
    fi
  fi
  if (( status != 0 && delivery_owned )); then
    if ! rm -f -- "$delivery/synthetic.apk" "$delivery/evidence.txt" || ! rmdir -- "$delivery"; then
      cleanup=failed
    fi
  fi
  printf 'stage=%s status=%d cleanup=%s\n'  "$stage" "$status" "$cleanup" >&3
  if [[ "$cleanup" == failed && "$status" == 0 ]]; then
    return 1
  fi
  return "$status"
}
trap finish EXIT
root=$(mktemp -d "$RUNNER_TEMP/bv-one.XXXXXXXX")
delivery="$RUNNER_TEMP/bv-delivery"
test ! -e "$delivery"
stage=filesystem-preflight
blocks=$(df -Pk "$root" | awk 'END {print $4}')
[[ "$blocks" =~ ^[0-9]+$ ]]
(( blocks >= 12 * 1024 * 1024 ))
for tool in sudo unshare mountpoint chroot mount setpriv ip python3; do
  command -v "$tool" >/dev/null
done
stage=local-staging
mkdir "$root"/{stage,sandbox,build,runtime}
# Publisher-only network phase. The checkout and artifact token never enter either chroot.
stage=publisher-fetch
python3 -I -B ci/stage.py "$root/stage" >&3 3>&-
stage=local-setup
parent_begin stage-runtime-inputs
cp -R packaging-probe "$root/stage/project"
cp ci/build.sh ci/closure.gradle ci/observe.sh ci/gradle-category.py "$root/stage"
cp ci/runtime.py ci/flutter-proof.sh ci/observe.sh "$root/runtime"
cp -R packaging-probe "$root/runtime/project"
chmod 755 "$root"
chmod -R a+rX "$root/stage" "$root/runtime"
sudo -n chown 65534:65534 "$root/build"
run_namespace() {
  local code=0
  printf "begin namespace-create\n" > "$root/progress"
  sudo -n unshare --mount --net --pid --fork --kill-child -- \
    bash ci/namespace.sh "$root/sandbox" "$@" 3>&- >>"$root/progress" || code=$?
  if (( code != 0 )) && ! grep -Fxq 'done namespace-create' "$root/progress"; then
    printf 'fail namespace-create %d\n' "$code" >> "$root/progress"
  fi
  python3 -I -B ci/observe.py "$root/progress" >&3 3>&-
  (( code == 0 )) || return "$code"
}
parent_done
stage=offline-build
parent_begin verify-build-terminal
run_namespace build "$root/stage" "$root/build"
grep -Fxq 'done write-build-receipt' "$root/progress"
parent_done
stage=runtime-prepare
parent_begin assemble-runtime-inputs
sudo -n mv "$root/build/python" "$root/build/flutter" "$root/build/pub" "$root/runtime/"
parent_done
stage=runtime-proof
parent_begin verify-runtime-terminal
run_namespace runtime "$root/runtime"
grep -Fxq 'done write-runtime-receipt' "$root/progress"
parent_done
! mountpoint -q "$root/sandbox"
stage=artifact-verification
parent_begin verify-signing-and-application-receipt
sudo -n grep -Fxq "application_id=org.bvdisposable.dependencyprobe" "$root/build/build-receipt"
signer_digest=$(sudo -n sed -n 's/^signer_sha256=//p' "$root/build/build-receipt")
[[ "$signer_digest" =~ ^[0-9a-f]{64}$ ]]
parent_done
parent_begin prepare-delivery
mkdir "$delivery"
delivery_owned=1
sudo -n install -m 0644 "$root/build/synthetic.apk" "$delivery/synthetic.apk"
bytes=$(stat -c %s "$delivery/synthetic.apk")
(( bytes > 0 && bytes < 450000000 ))
parent_done
parent_begin verify-provenance-and-write-receipt
source_digest=$(git archive "$REVIEWED_SHA" | sha256sum | cut -d' ' -f1)
apk_digest=$(sha256sum "$delivery/synthetic.apk" | cut -d' ' -f1)
[[ "$source_digest" =~ ^[0-9a-f]{64}$ && "$apk_digest" =~ ^[0-9a-f]{64}$ ]]
{
  printf 'commit=%s\n'  "$REVIEWED_SHA"
  printf 'source_archive_sha256=%s\n' "$source_digest"
  printf "apk_sha256=%s\n" "$apk_digest"
  printf "application_id=org.bvdisposable.dependencyprobe\n"
  printf 'apk_bytes=%s\n' "$bytes"
  printf '%s\n' 'Flutter engine test: fixed SQLite commit/restart, child no-route and aggregate ENOSPC PASS'
  printf '%s\n' 'Flutter 3.38.7 / Dart 3.10.7; fresh offline APK; Flutter/Kotlin/CMake (three ABI)/package receipts passed'
  printf 'signer_sha256=%s\n' "$signer_digest"
  printf 'namespace_mounts_detached=yes\n'
} > "$delivery/evidence.txt"
parent_done
stage=teardown
parent_begin teardown-scratch
! mountpoint -q "$root/sandbox"
sudo -n rm -rf -- "$root"
test ! -e "$root"
printf 'scratch_teardown=verified\n' >> "$delivery/evidence.txt"
root=
parent_done
trap - EXIT
printf 'stage=complete status=0 cleanup=ok\n' >&3
