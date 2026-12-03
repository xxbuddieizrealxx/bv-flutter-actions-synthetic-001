import csv
import hashlib
import json
import ssl
import urllib.error
from pathlib import Path, PurePosixPath
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

base = None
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
        raise Safe("manifest", "origin-refused")

plugin_portal = "https://plugins.gradle.org/m2/"
plugin_cdn = "plugins-artifacts.gradle.org"
kotlin_dsl = "org/gradle/kotlin/gradle-kotlin-dsl-plugins/5.2.0/"
plugin_paths = frozenset({
    *(kotlin_dsl + "gradle-kotlin-dsl-plugins-5.2.0." + ext
      for ext in ("jar", "module", "pom")),
    "org/gradle/kotlin/kotlin-dsl/org.gradle.kotlin.kotlin-dsl.gradle.plugin/5.2.0/"
    "org.gradle.kotlin.kotlin-dsl.gradle.plugin-5.2.0.pom",
    "org/jetbrains/kotlin/jvm/org.jetbrains.kotlin.jvm.gradle.plugin/1.9.20/"
    "org.jetbrains.kotlin.jvm.gradle.plugin-1.9.20.pom",
})


def plugin_target(item):
    relative, url, digest, _ = item
    path = relative.removeprefix("maven/")
    if (relative != "maven/" + path or path not in plugin_paths
            or url != plugin_portal + path
            or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
        return None
    group, artifact, version, filename = path.rsplit("/", 3)
    return f"https://{plugin_cdn}/{group.replace('/', '.')}/{artifact}/{version}/{digest}/{filename}"


class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, initial_url=None, target=None):
        self.initial_url = initial_url
        self.last_host = urlsplit(initial_url).hostname if initial_url else None
        self.target = target
        self.redirected = False

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.target is not None:
            # urllib normalizes Location before this callback. Compare the raw
            # header as well so normalization cannot admit an alternate URI.
            if (self.redirected or req.full_url != self.initial_url or code != 303
                    or headers.get_all("Location", []) != [self.target]
                    or newurl != self.target):
                raise Safe("redirect", "refused", code)
        else:
            try:
                check_url(newurl)
            except Safe:
                raise Safe("redirect", "refused", code) from None
        request = super().redirect_request(req, fp, code, msg, headers, newurl)
        if request is not None:
            self.redirected = True
            self.last_host = urlsplit(newurl).hostname
        return request


class Safe(Exception):
    def __init__(self, operation, category, status=None):
        self.operation, self.category, self.status = operation, category, status
        self.host = None


def network(action, operation):
    try:
        return action()
    except urllib.error.HTTPError as error:
        raise Safe(operation, "http", error.code) from None
    except (urllib.error.URLError, OSError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        category = ("tls" if isinstance(reason, ssl.SSLError) else
                    "timeout" if isinstance(reason, TimeoutError) else "transport")
        raise Safe(operation, category) from None


def fetch(item):
    relative, url, digest, length = item
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts:
        raise Safe("manifest", "invalid-destination")
    check_url(url)
    dest = base.joinpath(*path.parts)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        output = dest.open("xb")
    except FileExistsError:
        raise Safe("destination", "already-exists") from None
    except OSError:
        raise Safe("destination", "write") from None
    sha = hashlib.sha256()
    received = 0
    redirects = Redirects(url, plugin_target(item))
    try:
        with output:
            opener = urllib.request.build_opener(redirects)
            with network(lambda: opener.open(url, timeout=35), "request") as response:
                while chunk := network(lambda: response.read(1024 * 1024), "read"):
                    received += len(chunk)
                    if received > length:
                        raise Safe("integrity", "size-mismatch")
                    sha.update(chunk)
                    output.write(chunk)
    except Safe as error:
        error.host = redirects.last_host
        raise
    except OSError:
        raise Safe("destination", "write") from None
    if received != length or sha.hexdigest() != digest:
        reason = "size-mismatch" if received != length else "sha256-mismatch"
        error = Safe("integrity", reason)
        error.host = redirects.last_host
        raise error


def report(index, url, error):
    host = error.host or (urlsplit(url).hostname if url else None)
    data = dict(dependency=index, operation=error.operation, category=error.category)
    if host in allowed or (error.host == plugin_cdn and host == plugin_cdn):
        data["publisher"] = host
    if type(error.status) is int and 100 <= error.status <= 599:
        data["http_status"] = error.status
    print(json.dumps(data, sort_keys=True), flush=True)


def main():
    global base
    base = Path(sys.argv[1])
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
    if len({item[0] for item in queue}) != len(queue):
        raise Safe("manifest", "duplicate-destination")
    for relative, url, digest, length in queue:
        check_url(url)
        assert length > 0 and len(digest) == 64
    if "--verify-only" in sys.argv[2:]:
        print(f"Static publisher plan: {len(queue)} distinct verified-input destinations")
        raise SystemExit(0)
    with ThreadPoolExecutor(max_workers=12) as pool:
        for start in range(0, len(queue), 12):
            batch = {
                pool.submit(fetch, item): (index, item)
                for index, item in enumerate(queue[start:start + 12], start + 1)
            }
            for future in as_completed(batch):
                index, item = batch[future]
                try:
                    future.result()
                except Exception as error:
                    report(index, item[1], error if isinstance(error, Safe) else Safe("fetch", "unexpected"))
                    for pending in batch:
                        pending.cancel()
                    return 1
    print(f"Verified publisher inputs: {len(queue)}")
    return 0


if __name__ == "__main__":
    try:
        status = main()
    except Safe as error:
        report(0, None, error)
        status = 1
    except Exception:
        report(0, None, Safe("manifest-setup", "invalid"))
        status = 1
    sys.exit(status)
