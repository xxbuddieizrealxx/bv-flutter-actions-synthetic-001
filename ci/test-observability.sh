#!/bin/bash
# Local fixture only. The substitutes do not start a namespace or a build.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(mktemp -d "$PWD/.observability-fixture.XXXXXXXX")
trap 'rm -f "$root/bv-delivery/synthetic.apk" "$root/bv-delivery/evidence.txt" "$root/run.log" "$root/gradle.log" "$root/teardown-refused"; rmdir "$root/bv-delivery" 2>/dev/null || :; rmdir "$root"' EXIT
export RUNNER_TEMP="$root"
export REVIEWED_SHA
REVIEWED_SHA=$(git rev-parse HEAD)
mountpoint() { return 1; }
df() { printf 'fixture 0 0 20000000\n'; }
chroot() { return 99; }; unshare() { return 99; }; mount() { return 99; }; setpriv() { return 99; }; ip() { return 99; }
python3() {
  if [[ "$*" == *ci/stage.py* ]]; then return 0; fi
  command "$FIXTURE_PYTHON" "$@"
}
sudo() {
  shift
  case "$1" in
    rm)
      if [[ "$CASE" == teardown && ! -e "$RUNNER_TEMP/teardown-refused" ]]; then
        : > "$RUNNER_TEMP/teardown-refused"
        return 41
      fi
      command "$@";;
    grep|sed|install) command "$@";;
    chown|mv) return 0;;
    unshare)
      [[ "$CASE" != namespace ]] || return 42
      printf 'done namespace-create\n'
      local target
      target=$(find "$RUNNER_TEMP" -maxdepth 1 -name 'bv-one.*' -print -quit)
      if [[ "$*" == *' build '* ]]; then
        printf 'begin resolve-flutter-tool-offline\ndone resolve-flutter-tool-offline\nbegin resolve-app-pub-offline\ndone resolve-app-pub-offline\n'
        if [[ "$CASE" == gradle ]]; then
          printf 'begin assemble-offline-gradle\nRAW_SECRET_CANARY\nfail unrecognized-secret 55\n'
          python3 -I -B ci/gradle-category.py "$RUNNER_TEMP/gradle.log" 37
          return 37
        fi
        [[ "$CASE" == marker ]] || printf 'done write-build-receipt\n'
        printf 'fixture' > "$target/build/synthetic.apk"
        if [[ "$CASE" == signing ]]; then
          printf 'application_id=unknown\n' > "$target/build/build-receipt"
        else
          printf 'application_id=org.bvdisposable.dependencyprobe\n' > "$target/build/build-receipt"
        fi
        printf 'signer_sha256=%064d\nRAW_ARTIFACT_CANARY\n' 0 >> "$target/build/build-receipt"
      else
        if [[ "$CASE" == child ]]; then
          printf 'begin flutter-child-proof\ndone flutter-child-start\nfail flutter-child-exit-status 29\nfail flutter-child-proof 1\n'
          return 1
        fi
        printf 'done write-runtime-receipt\n'
      fi;;
    *) return 98;;
  esac
}
export FIXTURE_PYTHON=${FIXTURE_PYTHON:-python3}
export -f mountpoint df chroot unshare mount setpriv ip python3 sudo
printf '> Task :app:compileDebugKotlin FAILED\nRAW_GRADLE_CANARY\n' > "$root/gradle.log"
for CASE in namespace gradle child marker signing teardown pass; do
  export CASE
  status=0
  output=$(bash ci/run.sh 2>&1) || status=$?
  case "$CASE" in
    namespace) [[ "$status" == 42 && "$output" == *'operation=namespace-create event=fail status=42'* &&
      "$output" == *'last_completed=stage-runtime-inputs'* ]];;
    gradle) [[ "$status" == 37 && "$output" == *'operation=gradle-kotlin event=fail status=37'* &&
      "$output" == *'last_completed=resolve-app-pub-offline'* ]];;
    child) [[ "$status" == 1 && "$output" == *'operation=flutter-child-exit-status event=fail status=29'* ]];;
    marker) [[ "$status" != 0 && "$output" == *'operation=verify-build-terminal event=fail'* ]];;
    signing) [[ "$status" != 0 && "$output" == *'operation=verify-signing-and-application-receipt event=fail'* ]];;
    teardown) [[ "$status" == 41 && "$output" == *'operation=teardown-scratch event=fail status=41'* ]];;
    pass) [[ "$status" == 0 && "$output" == *'stage=complete status=0 cleanup=ok'* ]]
      grep -Fxq 'scratch_teardown=verified' "$root/bv-delivery/evidence.txt"
      grep -Fxq 'application_id=org.bvdisposable.dependencyprobe' "$root/bv-delivery/evidence.txt"
      ! grep -q RAW_ARTIFACT_CANARY "$root/bv-delivery/evidence.txt";;
  esac
  [[ "$output" != *CANARY* && "$output" != *unrecognized-secret* && "$output" == *cleanup=ok* ]]
  [[ -z "$(find "$root" -maxdepth 1 -name 'bv-one.*' -print -quit)" ]]
  if [[ "$CASE" != pass ]]; then [[ ! -e "$root/bv-delivery" ]]; fi
  printf 'PASS %s\n' "$CASE"
done
printf 'raw-input marker with no classifier\n' > "$root/gradle.log"
[[ "$(python3 -I -B ci/gradle-category.py "$root/gradle.log" 7 | tr -d '\r')" == 'fail gradle-unknown 7' ]]
printf 'PASS unknown Gradle category\n'
