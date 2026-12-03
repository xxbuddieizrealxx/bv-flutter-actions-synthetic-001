"""Translate only bounded protocol records to public, fixed-field evidence."""
import re
import sys

OPERATIONS = frozenset({
    "assemble-offline-gradle",
    "gradle-resolution",
    "gradle-flutter",
    "gradle-kotlin",
    "gradle-cmake",
    "gradle-package",
    "gradle-unknown",
    "namespace-create",
    "resolve-app-pub-offline",
    "flutter-child-exit-status",
    "verify-apk-identity",
    "verify-apk-signer",
    "build-unprivileged-entry",
    "child-network-denied",
    "child-shared-storage-denied",
    "child-sqlite-readback",
    "compile-python",
    "compile-sqlite",
    "configure-python",
    "enter-unprivileged-chroot",
    "extract-android-build-tools",
    "extract-android-cmake",
    "extract-android-ndk",
    "extract-android-platform",
    "extract-flutter",
    "extract-gradle",
    "extract-jdk",
    "extract-python",
    "extract-sqlite",
    "flutter-child-exit",
    "flutter-child-proof",
    "flutter-child-restart",
    "flutter-child-start",
    "flutter-child-verified",
    "install-python",
    "mount-devices",
    "mount-host-tools",
    "mount-proc",
    "mount-readonly-input",
    "mount-writable-work",
    "namespace-layout",
    "namespace-loopback",
    "namespace-propagation",
    "namespace-root",
    "resolve-flutter-tool-offline",
    "runtime-copy-project",
    "runtime-resolve-pub-offline",
    "runtime-unprivileged-entry",
    "seal-root-mount",
    "stage-clean-android-project",
    "stage-pub-cache",
    "start-flutter-tool-offline",
    "verify-android-layout",
    "verify-apk-and-signer",
    "verify-cmake-tasks",
    "verify-flutter-identity",
    "verify-flutter-kotlin-package-tasks",
    "verify-flutter-tester",
    "verify-jdk",
    "verify-python-install",
    "verify-python-sqlite-linkage",
    "verify-sqlite-source",
    "write-build-receipt",
    "write-runtime-receipt",
})
RECORD = re.compile(rb"(begin|done|fail) ([a-z0-9-]+)(?: ([1-9][0-9]{0,2}))?")


def summarize(raw):
    last = active = "none"
    result = "no-operation"
    status = None
    discarded = False
    for line in raw.split(b"\n")[:192]:
        if not line:
            continue
        match = RECORD.fullmatch(line.removesuffix(b"\r"))
        if not match:
            discarded = True
            continue
        verb, token, exit_code = match.groups()
        op = token.decode("ascii")
        if op not in OPERATIONS or (verb == b"fail") != (exit_code is not None):
            discarded = True
            continue
        if exit_code and int(exit_code) > 255:
            discarded = True
            continue
        if verb == b"begin":
            active, result, status = op, "incomplete", None
        elif verb == b"done":
            last = op
            if active == op:
                result = "completed"
        else:
            active, result, status = op, "failed", int(exit_code)
        print(f"operation={op} event={verb.decode()}" +
              (f" status={int(exit_code)}" if exit_code else ""))
    print(f"operation={active} result={result} last_completed={last}" +
          (f" status={status}" if status is not None else ""))
    if discarded:
        print("diagnostic_record=discarded")


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as source:
        summarize(source.read(16384))
