"""Write release archives that hold only what a reader needs.

Every source and notice archive is written through ``ReleaseArchive`` and then
checked. It leaves out by-products such as bytecode and Finder files, replaces
the build machine's own folders in text records with placeholders, and refuses
to leave an archive on disk that still names those folders.
"""
import hashlib
import json
from pathlib import Path, PurePath
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]

JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}
JUNK_DIRECTORIES = {"__pycache__"}
JUNK_SUFFIXES = (".pyc", ".pyo", ".orig", ".rej", ".swp", "~")
# Rebuilding needs these two guides. The other documents describe the
# application or the state of a release and belong with the source tag.
REBUILD_GUIDES = ("docs/BUILD.md", "docs/LICENSING.md")
# Words in a recipe's file name that tie it to a platform. Windows and Linux
# take their native libraries from Conda; the Mac builds its own.
PLATFORM_WORDS = {"mac": ("macos",), "win": ("windows", "conda"), "linux": ("linux", "conda")}
BUILD_PLATFORMS = {"darwin": "mac", "win32": "win", "linux": "linux"}
PLATFORM_TITLES = {"mac": "macOS Apple Silicon", "win": "Windows x64", "linux": "Linux x64"}
# Records larger than this are source archives, not text worth rewriting.
SCRUB_LIMIT = 8 * 1024 * 1024
SCAN_CHUNK = 4 * 1024 * 1024
SCAN_OVERLAP = 1024
# Written at the top of an archive in which any record was rewritten.
REWRITTEN_LIST = "rewritten-records.json"


def is_junk(name):
    """True for by-products that no reader of a release archive needs."""
    parts = [part.lower() for part in Path(str(name).replace("\\", "/")).parts]
    return bool(parts) and (parts[-1] in JUNK_NAMES or parts[-1].endswith(JUNK_SUFFIXES)
                            or any(part in JUNK_DIRECTORIES for part in parts))


def ignore_junk(_directory, names):
    """``shutil.copytree`` filter that leaves by-products behind."""
    return [name for name in names if is_junk(name)]


def other_platform(name, platform):
    """True when a path, by a word in it, belongs to other platforms only.

    ``notices/conda/x.txt`` belongs to Windows and Linux, and
    ``notices/conda/x-windows.txt`` to Windows alone.
    """
    every = {word for words in PLATFORM_WORDS.values() for word in words}
    named_for = {word for word in every if word in str(name).replace("\\", "/").lower()}
    return bool(named_for) and not named_for <= set(PLATFORM_WORDS[platform])


def reference_filter(root, platform):
    """``shutil.copytree`` filter for one platform's copy of ``third_party``."""
    def ignore(directory, names):
        relative = Path(directory).relative_to(root)
        return [name for name in names
                if is_junk(name) or other_platform((relative / name).as_posix(), platform)]
    return ignore


def _path_pattern(path):
    path = path if isinstance(path, PurePath) else Path(path)
    parts = list(path.parts)
    anchor = parts.pop(0).rstrip("\\/") if path.anchor else ""
    if not parts:
        return None
    # Either separator, repeated, also matches JSON-escaped Windows paths.
    separator = r"[\\/]+"
    pattern = re.escape(anchor) + separator + separator.join(re.escape(part) for part in parts)
    return re.compile(pattern.encode(), re.IGNORECASE)


def machine_paths(root=ROOT, home=None):
    """Patterns for this machine's checkout and home folder, longest first."""
    home = Path.home() if home is None else home
    found = []
    for path, placeholder in ((root, b"<openscope>"), (home, b"<home>")):
        path = path if isinstance(path, PurePath) else Path(path)
        # A home such as /root is too short to tell apart from ordinary text.
        if placeholder == b"<home>" and len(path.parts) < 3:
            continue
        pattern = _path_pattern(path)
        if pattern:
            found.append((pattern, placeholder))
    return found


def scrub(data, patterns=None):
    """Replace this machine's folders in a text record; leave binary data alone."""
    patterns = machine_paths() if patterns is None else patterns
    if len(data) > SCRUB_LIMIT or b"\0" in data[:4096]:
        return data
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    for pattern, placeholder in patterns:
        data = pattern.sub(lambda _match, value=placeholder: value, data)
    return data


def scrub_text(text, patterns=None):
    return scrub(text.encode("utf-8"), patterns).decode("utf-8")


def recipe_files(platform, profile, root=ROOT):
    """Build scripts and pinned inputs for one platform.

    A file whose path names only other platforms is left out unless this
    platform's runtime profile pins it as a recipe.
    """
    pinned = {entry["path"].replace("\\", "/") for entry in profile.get("recipes", [])}
    for directory in ("scripts", "third_party"):
        for file in sorted((root / directory).rglob("*")):
            name = file.relative_to(root).as_posix()
            if not file.is_file() or is_junk(name):
                continue
            if name in pinned or not other_platform(name, platform):
                yield file, name


def source_commit(root=ROOT):
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", commit) else None


def uncommitted_changes(root=ROOT):
    """True when the checkout differs from its commit, so is not a release build."""
    try:
        result = subprocess.run(["git", "status", "--porcelain", "--", "backend", "desktop", "docs", "scripts", "third_party"],
                                cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and bool(result.stdout.strip())


def source_index(version, platform, rows, root=ROOT):
    """The README placed at the top of a source archive."""
    commit = source_commit(root)
    unreleased = ["**Not a release build.** This archive was made from a checkout with changes",
                  "that are not in that commit.", ""] if commit and uncommitted_changes(root) else []
    lines = [
        f"# OpenScope {version} third-party sources: {PLATFORM_TITLES[platform]}",
        "",
        "Source code, build recipes and patches for third-party components bundled in",
        f"the OpenScope {version} {PLATFORM_TITLES[platform]} package. Use them with the application",
        f"source at tag `v{version}`" + (f" (commit `{commit}`)." if commit else "."),
        "",
        *unreleased,
        "| Path | Contents |",
        "| --- | --- |",
        *[f"| `{path}` | {description} |" for path, description in rows],
        "",
        "To rebuild or replace a library, start with \"LGPL library replacement and",
        "rebuilding\" in `docs/LICENSING.md`, then follow `docs/BUILD.md`. Links in",
        "those two guides that lead to files outside this archive refer to the",
        "application source at the tag above.",
        "",
        "A collected notice file can have its component's name and version in front of",
        "its upstream name. Where one notice refers to another by its upstream name,",
        "such as `README.ijg`, the file is the one beside it whose name ends that way.",
        "",
        "Records written by the build name its checkout as `<openscope>` and the",
        "builder's home folder as `<home>`. Where a record was changed this way, the",
        "SHA-256 values recorded for it elsewhere in this archive are those of the",
        f"original file on the build machine. `{REWRITTEN_LIST}` lists each such record",
        "with the SHA-256 of the original and of the copy in this archive.",
        "",
    ]
    return "\n".join(lines)


class ReleaseArchive:
    """A ZIP that drops by-products and machine paths as it is written."""

    def __init__(self, target, compression=zipfile.ZIP_DEFLATED, patterns=None):
        self.target = Path(target)
        self.patterns = machine_paths() if patterns is None else patterns
        self.archive = zipfile.ZipFile(self.target, "w", compression=compression)
        self.names = set()
        self.rewritten = []
        self.complete = False

    def __enter__(self):
        return self

    def __exit__(self, kind, _value, _traceback):
        if kind is None and self.rewritten:
            # Lets a reader check a rewritten record against the hash kept for its original.
            self.archive.writestr(REWRITTEN_LIST, json.dumps({
                "note": "Records in which the build machine's folders were replaced by <openscope> and <home>.",
                "records": self.rewritten}, indent=2) + "\n", compress_type=self.archive.compression)
        self.archive.close()
        if kind is not None:
            self.target.unlink(missing_ok=True)
            return False
        check_archive(self.target, self.patterns)
        self.complete = True
        return False

    def add(self, source, name):
        """Add one file. Returns False when it is a by-product or a repeat."""
        name = Path(str(name).replace("\\", "/")).as_posix()
        if is_junk(name) or name in self.names:
            return False
        source = Path(source)
        self.names.add(name)
        if source.stat().st_size > SCRUB_LIMIT:
            self.archive.write(source, name)
            return True
        data = source.read_bytes()
        cleaned = scrub(data, self.patterns)
        if cleaned == data:
            self.archive.write(source, name)
        else:
            self.archive.writestr(zipfile.ZipInfo.from_file(source, name), cleaned,
                                  compress_type=self.archive.compression)
            self.rewritten.append({"path": name, "original_sha256": hashlib.sha256(data).hexdigest(),
                                   "archived_sha256": hashlib.sha256(cleaned).hexdigest()})
        return True

    def add_tree(self, directory, prefix):
        directory = Path(directory)
        for file in sorted(directory.rglob("*")):
            if file.is_file():
                self.add(file, Path(prefix, file.relative_to(directory)).as_posix())

    def add_text(self, name, text):
        self.names.add(name)
        self.archive.writestr(name, scrub_text(text, self.patterns), compress_type=self.archive.compression)

    def add_json(self, name, value):
        self.add_text(name, json.dumps(value, indent=2) + "\n")


def archive_problems(target, patterns=None):
    """Everything in a finished archive that should not be published."""
    patterns = machine_paths() if patterns is None else patterns
    problems = []
    with zipfile.ZipFile(target) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            if is_junk(info.filename):
                problems.append(f"{info.filename}: build by-product")
                continue
            with archive.open(info) as stream:
                carried = b""
                while chunk := stream.read(SCAN_CHUNK):
                    window = carried + chunk
                    if any(pattern.search(window) for pattern, _placeholder in patterns):
                        problems.append(f"{info.filename}: names a folder on the build machine")
                        break
                    carried = window[-SCAN_OVERLAP:]
    return problems


def check_archive(target, patterns=None):
    """Remove and reject an archive that holds by-products or machine paths."""
    problems = archive_problems(target, patterns)
    if problems:
        Path(target).unlink(missing_ok=True)
        shown = "\n  ".join(problems[:20])
        more = f"\n  and {len(problems) - 20} more" if len(problems) > 20 else ""
        raise ValueError(f"{Path(target).name} was not written. It would publish:\n  {shown}{more}")


def write_notices(target, resources):
    """Mirror the notices shipped inside the packaged app.

    The backend keeps its own copy of the reference licences so that it stays
    complete on its own. An identical copy is written once.
    """
    resources = Path(resources)
    licenses = resources / "licenses"
    backend = resources / "backend/THIRD_PARTY_LICENSES"
    for directory in (licenses, backend):
        if not directory.is_dir():
            raise ValueError(f"Packaged notices are missing: {directory}")
    with ReleaseArchive(target, zipfile.ZIP_DEFLATED) as archive:
        archive.add_tree(licenses, "licenses")
        for file in sorted(backend.rglob("*")):
            if not file.is_file():
                continue
            relative = file.relative_to(backend)
            twin = licenses / relative
            if twin.is_file() and twin.read_bytes() == file.read_bytes():
                continue
            archive.add(file, Path("backend/THIRD_PARTY_LICENSES", relative).as_posix())
    return target
