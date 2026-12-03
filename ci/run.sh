#!/bin/bash
set -euo pipefail
umask 077
exec 3>&1
exec >/dev/null 2>&1
stage=preflight
root=
finish() {
  local status=$? cleanup=not-needed
  trap - EXIT
  if [[ -n "$root" ]]; then
    cleanup=failed
    if ! mountpoint -q "$root/sandbox" && sudo -n rm -rf -- "$root" && [[ ! -e "$root" ]]; then
      cleanup=ok
    fi
  fi
  printf 'stage=%s status=%d cleanup=%s\n' "$stage" "$status" "$cleanup" >&3
  if [[ "$cleanup" == failed && "$status" == 0 ]]; then
    return 1
  fi
  return "$status"
}
trap finish EXIT
root=$(mktemp -d "$RUNNER_TEMP/bv-one.XXXXXXXX")
delivery="$RUNNER_TEMP/bv-delivery"
test ! -e "$delivery"
stage=local-staging
mkdir "$root"/{stage,sandbox,build,runtime}
# Publisher-only network phase. The checkout and artifact token never enter either chroot.
stage=publisher-fetch
python3 -I -B ci/stage.py "$root/stage" >&3 3>&-
stage=local-setup
cp -R packaging-probe "$root/stage/project"
cp ci/build.sh ci/closure.gradle "$root/stage"
cp ci/runtime.py ci/flutter-proof.sh "$root/runtime"
cp -R packaging-probe "$root/runtime/project"
chmod 755 "$root"
chmod -R a+rX "$root/stage" "$root/runtime"
sudo -n chown 65534:65534 "$root/build"
stage=offline-build
sudo -n unshare --mount --net --pid --fork --kill-child --   bash ci/namespace.sh "$root/sandbox" build "$root/stage" "$root/build" 3>&-
stage=runtime-proof
sudo -n mv "$root/build/python" "$root/build/flutter" "$root/build/pub" "$root/runtime/"
sudo -n unshare --mount --net --pid --fork --kill-child --   bash ci/namespace.sh "$root/sandbox" runtime "$root/runtime" > "$root/runtime-receipt" 3>&-
grep -Fx 'Flutter engine test: fixed SQLite commit/restart, child no-route and aggregate ENOSPC PASS' "$root/runtime-receipt"
! mountpoint -q "$root/sandbox"
stage=artifact-verification
mkdir "$delivery"
sudo -n install -m 0644 "$root/build/synthetic.apk" "$delivery/synthetic.apk"
bytes=$(stat -c %s "$delivery/synthetic.apk")
(( bytes > 0 && bytes < 450000000 ))
{
  printf 'commit=%s\n' "$REVIEWED_SHA"
  printf 'source_archive_sha256=%s\n' "$(git archive "$REVIEWED_SHA" | sha256sum | cut -d' ' -f1)"
  sha256sum "$delivery/synthetic.apk" | cut -d' ' -f1
  printf 'apk_bytes=%s\n' "$bytes"
  cat "$root/runtime-receipt"
  sudo -n cat "$root/build/build-receipt"
  printf 'namespace_mounts_detached=yes\n'
} > "$delivery/evidence.txt"
stage=teardown
! mountpoint -q "$root/sandbox"
sudo -n rm -rf -- "$root"
test ! -e "$root"
printf 'scratch_teardown=verified\n' >> "$delivery/evidence.txt"
root=
trap - EXIT
printf 'stage=complete status=0 cleanup=ok\n' >&3
