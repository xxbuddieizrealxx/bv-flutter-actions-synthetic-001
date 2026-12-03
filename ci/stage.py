import csv
import hashlib
from pathlib import Path, PurePosixPath
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

base = Path(sys.argv[1])
pins = Path(__file__).resolve().parent
allowed = {"dl.google.com", "storage.googleapis.com", "repo.maven.apache.org", "repo1.maven.org",
           "plugins.gradle.org", "services.gradle.org", "github.com",
           "release-assets.githubusercontent.com", "pub.dev", "www.python.org",
           "www.sqlite.org", "aka.ms", "download.java.net", "download.microsoft.com", "www.googleapis.com", "download.visualstudio.microsoft.com"}

def rows(name):
    with (pins / name).open(encoding="utf-8") as source:
        return list(csv.DictReader(source, delimiter="\t"))

from urllib.parse import unquote, urlsplit

def check_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in allowed:
        raise ValueError("unapproved publisher hostname")

class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch(item):
    relative, url, digest, length = item
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("invalid destination")
    check_url(url)
    dest = base.joinpath(*path.parts)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256()
    received = 0
    with urllib.request.build_opener(Redirects()).open(url, timeout=35) as response:
        with dest.open("xb") as output:
            while chunk := response.read(1024 * 1024):
                received += len(chunk)
                if length and received > length:
                    raise ValueError(f"oversized input: {relative}")
                sha.update(chunk)
                output.write(chunk)
    if sha.hexdigest() != digest or (length and length != received):
        raise ValueError(f"pin mismatch: {relative}")

inventory = rows("inventory.tsv")
sizes = {row["sha256"]: int(row["size_bytes"]) for row in inventory}
maven = rows("maven.tsv")
archives = rows("archives.tsv")
assert len(maven) == 619 and len(archives) == 124
queue = [(f'maven/{r["relative_path"]}', r["public_url"], r["sha256"], sizes[r["sha256"]])
         for r in maven]
for r in archives:
    group, name = r["group"], r["filename"]
    if name.endswith(".deb"):
        continue
    if group.startswith("engine"):
        prefix = "/download/storage/v1/b/download.flutter.io/o/"
        engine_path = urlsplit(r["public_url"]).path
        if not engine_path.startswith(prefix):
            raise ValueError("unexpected Flutter engine origin")
        name = unquote(engine_path.removeprefix(prefix))
        if not name.startswith("io/flutter/") or PurePosixPath(name).name != r["filename"]:
            raise ValueError("unexpected Flutter engine coordinate")
        target = f"engine/{name}"
    elif group == "pub-lock":
        target = f"pub/{name}"
    else:
        target = f"archives/{name}"
    queue.append((target, r["public_url"], r["sha256"], int(r["size_bytes"])))
queue.append(("archives/jdk.tar.gz",
              "https://aka.ms/download-jdk/microsoft-jdk-21.0.13.1-1-linux-x64.tar.gz",
              "db216ae5c3a06bbaa0753a3ee538398da41ff6b44037f71c27a20bc4521733b7",
              206923921))
assert len({item[0] for item in queue}) == len(queue)
for relative, url, digest, length in queue:
    check_url(url)
    assert length > 0 and len(digest) == 64
if "--verify-only" in sys.argv[2:]:
    print(f"Static publisher plan: {len(queue)} distinct verified-input destinations")
    raise SystemExit(0)
with ThreadPoolExecutor(max_workers=12) as pool:
    for _ in pool.map(fetch, queue):
        pass
print(f"Verified publisher inputs: {len(queue)}")

