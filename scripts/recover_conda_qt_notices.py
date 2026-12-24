"""Write the notices for the third-party code inside Qt Base.

Conda's Qt package ships only the LGPL text. Qt Base, the part of Qt that the
backend freezes, also holds code from other projects, and Qt records each one
in a qt_attribution.json file in its source. This script reads those records
from the Qt source archive that the build retains, and writes every entry with
its copyright notice and licence text to
third_party/notices/conda/qt-<version>-third-party-licenses.txt, which the
licence collector then ships next to the LGPL text.

    python scripts/recover_conda_qt_notices.py 6.12.1 build/conda-sources/qt-everywhere-src-6.12.1.tar.xz

Run it again when the Qt version changes, then review and commit the result,
with its new SHA-256 in third_party/license-origins.json.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

from notice_supplements import CRATE_NOTICES, QT_LIBRARIES, QT_PLUGINS

# Entries for code that Qt builds only for another system, or only to test Qt.
OTHER_SYSTEMS = {
    "android-native-style": "Android",
    "android-gradle-wrapper": "Android",
    "dejayvu": "WebAssembly",
    "cocoa-platform-plugin": "macOS",
    "qeventdispatcher_cf": "macOS and iOS",
    "cmake-runcmake-test-modules": "Qt's own tests",
}
# Libraries that Qt can take from its own copy or from a separate package.
OWN_OR_SEPARATE = "zlib, libpng, libjpeg, FreeType, HarfBuzz, PCRE2, SQLite and double-conversion"


def _text(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _resolve(folder, name):
    parts = []
    for part in (PurePosixPath(folder) / name).parts:
        if part == "..":
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def _read(archive_path, wanted):
    """Files of qtbase, by path inside it, for which ``wanted`` is true."""
    found = {}
    with tarfile.open(archive_path) as archive:
        for member in archive:
            if not member.isfile():
                continue
            _top, separator, inside = member.name.partition("/qtbase/")
            if separator and wanted(inside):
                found[inside] = archive.extractfile(member).read()
    return found


def _as_list(value):
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def attributions(files):
    """Every attribution entry under qtbase/src, with the folder it is in."""
    found = []
    for path in sorted(files):
        if not path.endswith("/qt_attribution.json"):
            continue
        # Qt's records hold raw line breaks inside strings.
        data = json.loads(_text(files[path]), strict=False)
        for entry in data if isinstance(data, list) else [data]:
            found.append((str(PurePosixPath(path).parent), entry))
    return found


def licence_ids(expression):
    return [part for part in re.split(r"\s+(?:OR|AND|WITH)\s+|[()]", expression or "") if part.strip()]


def built_names(files):
    """The libraries and plugins that Qt Base's build files define."""
    libraries, plugins = set(), set()
    for path, data in files.items():
        if not path.endswith("CMakeLists.txt"):
            continue
        text = _text(data)
        # A module named FooPrivate builds the library Qt6Foo.
        libraries.update(f"Qt6{name.removesuffix('Private')}"
                         for name in re.findall(r"qt_internal_add_module\(\s*(\w+)", text))
        plugins.update(re.findall(r"qt_internal_add_plugin\(\s*\w+\s+OUTPUT_NAME\s+([\w-]+)", text))
    return sorted(libraries), sorted(plugins)


def recover(version, archive_path, url):
    first = _read(archive_path, lambda inside: inside.startswith("LICENSES/") or (
        inside.startswith("src/") and inside.endswith(("/qt_attribution.json", "/CMakeLists.txt"))))
    entries = attributions(first)
    if not entries:
        raise ValueError("This archive has no qtbase/src attribution records")
    needed = set()
    for folder, entry in entries:
        for name in _as_list(entry.get("LicenseFiles")) + _as_list(entry.get("LicenseFile")) \
                + _as_list(entry.get("CopyrightFile")):
            needed.add(_resolve(folder, name))
    texts = _read(archive_path, lambda inside: inside in needed)
    absent = sorted(needed - set(texts))
    if absent:
        raise ValueError("Qt's records name files that the archive lacks: " + ", ".join(absent))
    standard = {PurePosixPath(path).stem: _text(data) for path, data in first.items() if path.startswith("LICENSES/")}
    libraries, plugins = built_names(first)
    if not libraries or not plugins:
        raise ValueError("Could not read the names of Qt Base's libraries and plugins from its build files")

    sections, used, left_out = [], [], []
    for folder, entry in sorted(entries, key=lambda item: (item[1].get("Name", "").lower(), item[1].get("Id", ""))):
        if entry.get("Id") in OTHER_SYSTEMS:
            left_out.append(f"{entry['Name']} ({OTHER_SYSTEMS[entry['Id']]})")
            continue
        lines = [f"=== {entry['Name']} ({entry.get('Id', 'no id')}) ===",
                 f"In Qt's source: qtbase/{folder}",
                 f"Used by: {entry.get('QDocModule', 'not stated')}. {' '.join(str(entry.get('QtUsage', '')).split())}".rstrip()]
        if entry.get("Version"):
            lines.append(f"Version: {entry['Version']}")
        if entry.get("Homepage"):
            lines.append(f"Homepage: {entry['Homepage']}")
        lines.append(f"Licence: {entry.get('License', 'not stated')} ({entry.get('LicenseId', 'no identifier')})")
        copyright_lines = _as_list(entry.get("Copyright"))
        for name in _as_list(entry.get("CopyrightFile")):
            copyright_lines += _text(texts[_resolve(folder, name)]).strip().splitlines()
        lines.append("Copyright:")
        lines += [f"  {line.strip()}" for line in copyright_lines if line.strip()] or ["  none stated in Qt's record"]
        own = [_resolve(folder, name) for name in _as_list(entry.get("LicenseFiles")) + _as_list(entry.get("LicenseFile"))]
        for path in own:
            if path.startswith("LICENSES/"):
                used.append(PurePosixPath(path).stem)
                lines.append(f"Licence text: the standard text {PurePosixPath(path).stem}, at the end of this file.")
            else:
                lines += [f"Licence text, qtbase/{path}:", "", _text(texts[path]).strip(), ""]
        if not own:
            for identifier in licence_ids(entry.get("LicenseId")):
                if identifier in standard:
                    used.append(identifier)
                    lines.append(f"Licence text: the standard text {identifier}, at the end of this file.")
                else:
                    lines.append(f"Licence text: Qt's source holds no text for {identifier}.")
        sections.append("\n".join(lines).rstrip())
    for identifier in sorted(set(used)):
        sections.append(f"=== Standard text: {identifier} ===\n\n{standard[identifier].strip()}")

    with open(archive_path, "rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    header = f"""Third-party code inside Qt Base {version}

Qt is under the LGPL version 3, whose text is beside this file. Qt Base, the
part of Qt in this package, also holds code from other projects. Qt records
each one in a qt_attribution.json file in its source. This file gives every
record under qtbase/src with its copyright notice and licence text, taken from
{url}
SHA-256 {digest}

Where a record has its own licence file, that text follows it. Otherwise the
record names a standard text. Each standard text is given once, at the end, as
Qt's source holds it.

Qt can use its own copy of some libraries or a separate one. They are
{OWN_OR_SEPARATE}.
A Qt that uses separate copies does not hold Qt's copy, and the separate
package brings its own notices. Those records are kept here either way, so
that this list matches Qt's.

Left out, because Qt builds them only for other systems or only to test
itself: {'; '.join(left_out) or 'nothing'}.

{QT_LIBRARIES} {' '.join(libraries)}
{QT_PLUGINS} {' '.join(plugins)}

Written by scripts/recover_conda_qt_notices.py.
"""
    return header + "\n" + "\n\n".join(sections) + "\n"


def recorded_url(archive_path):
    """The address the build recorded for this archive, if its receipt is beside it."""
    receipt = Path(archive_path).resolve().parents[1] / "conda-source-notices.json"
    if not receipt.is_file():
        return None
    for entry in json.loads(receipt.read_text(encoding="utf-8")).values():
        for source in entry.get("sources", []):
            if PurePosixPath(source["path"].replace("\\", "/")).name == Path(archive_path).name and source.get("url"):
                return source["url"]
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", help="the Qt version, such as 6.12.1")
    parser.add_argument("archive", type=Path, help="the retained Qt source archive")
    parser.add_argument("--url", help="where the archive came from, when the build's receipt is not beside it")
    args = parser.parse_args()
    url = args.url or recorded_url(args.archive)
    if not url:
        raise SystemExit("Give the archive's address with --url")
    target = CRATE_NOTICES / f"qt-{args.version}-third-party-licenses.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(recover(args.version, args.archive, url), encoding="utf-8", newline="\n")
    print("Wrote", target)


if __name__ == "__main__":
    main()
