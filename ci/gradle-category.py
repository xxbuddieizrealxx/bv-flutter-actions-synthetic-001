"""Classify an offline Gradle failure without forwarding any tool output."""
import re
import sys

TASK = re.compile(rb"^> Task :app:(compileFlutterBuildDebug|compileDebugKotlin|configureCMakeDebug|buildCMakeDebug|packageDebug)(?:\[(?:armeabi-v7a|arm64-v8a|x86_64)\])? FAILED$")
OPERATIONS = {
    b"compileFlutterBuildDebug": "gradle-flutter",
    b"compileDebugKotlin": "gradle-kotlin",
    b"configureCMakeDebug": "gradle-cmake",
    b"buildCMakeDebug": "gradle-cmake",
    b"packageDebug": "gradle-package",
}
RESOLUTION = re.compile(rb"^\s*(?:> )?Could not resolve (?:all|plugin|files|[A-Za-z0-9_.-]+:)")


def classify(raw):
    categories = set()
    for line in raw.splitlines():
        task = TASK.fullmatch(line)
        if task:
            categories.add(OPERATIONS[task.group(1)])
        elif RESOLUTION.match(line):
            categories.add("gradle-resolution")
    return next(iter(categories)) if len(categories) == 1 else "gradle-unknown"


if __name__ == "__main__":
    status = int(sys.argv[2])
    assert 1 <= status <= 255
    with open(sys.argv[1], "rb") as source:
        source.seek(0, 2)
        source.seek(max(0, source.tell() - 256 * 1024))
        print(f"fail {classify(source.read())} {status}")
