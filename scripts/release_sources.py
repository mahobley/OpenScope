"""Fetch the sources that a release archive carries beyond the native build's own.

``third_party/release-sources.json`` lists them: the LGPL and MPL parts of the
Electron shell, and MPL or separately downloaded code that is compiled into
other libraries. Each is checked against a pinned digest before it is used.

Archives that a server generates on request (a tag archive, a googlesource
folder archive) are not the same bytes on every download, so those are pinned
by ``content_sha256``: a digest over the names and contents of their files.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tarfile
import time
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from notice_supplements import copyleft_only, crates  # noqa: E402

MANIFEST = ROOT / "third_party/release-sources.json"
CACHE = ROOT / "build/release-sources"


def file_digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def content_digest(path):
    """A digest of a tar archive's file names and contents, in name order."""
    total = hashlib.sha256()
    with tarfile.open(path) as archive:
        for member in sorted(archive.getmembers(), key=lambda item: item.name):
            if member.isfile():
                total.update(f"{member.name}\0{hashlib.file_digest(archive.extractfile(member), 'sha256').hexdigest()}\n".encode())
            elif member.issym() or member.islnk():
                total.update(f"{member.name}\0-> {member.linkname}\n".encode())
    return total.hexdigest()


def matches(path, entry):
    if "sha256" in entry:
        return file_digest(path) == entry["sha256"]
    return content_digest(path) == entry["content_sha256"]


def fetch(entry, cache=CACHE, root=ROOT):
    """The checked local copy of one source, downloading it when needed."""
    filename = entry["filename"]
    if Path(filename).name != filename or urlparse(entry["url"]).scheme != "https":
        raise ValueError(f"Invalid release source entry: {entry['name']}")
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / filename
    if target.is_file() and matches(target, entry):
        return target
    # The copy that this machine's native build downloaded, when there is one.
    built = root / entry["build_cache"] if entry.get("build_cache") else None
    if built and built.is_file() and matches(built, entry):
        shutil.copyfile(built, target)
        return target
    temporary = target.with_name(filename + ".part")
    try:
        for attempt in range(4):
            try:
                with urlopen(entry["url"], timeout=120) as response, temporary.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
                break
            except (URLError, TimeoutError, OSError):
                if attempt == 3:
                    raise
                time.sleep(5 * (attempt + 1))
        if not matches(temporary, entry):
            raise ValueError(f"{filename} does not match its pinned digest in {MANIFEST.name}")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def load(path=MANIFEST):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_electron(manifest, root=ROOT):
    """The pinned Electron sources must be those of the Electron being packaged."""
    installed = json.loads((root / "desktop/node_modules/electron/package.json").read_text(encoding="utf-8"))["version"]
    if installed != manifest["electron"]["version"]:
        raise ValueError(
            f"desktop/node_modules holds Electron {installed}, but {MANIFEST.name} pins the sources of "
            f"Electron {manifest['electron']['version']}. Update its Electron entries from that release's DEPS file.")


def check_crate_sources(manifest, notices, platform):
    """Every crate offered only under a copyleft licence needs its source listed for this platform."""
    listed = {(entry["crate"], entry["version"]) for entry in manifest["sources"]
              if "crate" in entry and platform in entry["platforms"]}
    absent = []
    for file in sorted(Path(notices).glob("native/*/*THIRDPARTY.yml")):
        for crate in crates(file.read_text(encoding="utf-8")):
            if copyleft_only(crate["license"]) and (crate["name"], crate["version"]) not in listed:
                absent.append(f"{crate['name']} {crate['version']} ({crate['license']}, in {file.parent.name})")
    if absent:
        raise ValueError(f"Add these crate sources to {MANIFEST.name} for {platform}: {', '.join(absent)}")


def release_sources(platform, cache=CACHE, root=ROOT, manifest=None):
    """Yield (file, name inside the archive) for one platform's extra sources."""
    manifest = load() if manifest is None else manifest
    check_electron(manifest, root)
    for entry in manifest["sources"]:
        if platform in entry["platforms"]:
            yield fetch(entry, cache, root), f"{entry['folder']}/{entry['filename']}"


def main():
    """Print the digests of every listed source, for writing the manifest."""
    for entry in load()["sources"]:
        cache = CACHE
        cache.mkdir(parents=True, exist_ok=True)
        target = cache / entry["filename"]
        if not target.is_file():
            with urlopen(entry["url"], timeout=120) as response, target.open("wb") as stream:
                shutil.copyfileobj(response, stream)
        print(entry["name"], "sha256", file_digest(target),
              "content_sha256", content_digest(target) if tarfile.is_tarfile(target) else "-")


if __name__ == "__main__":
    main()
