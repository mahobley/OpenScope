"""Licence texts that a bundled component's own files leave out.

``third_party/notice-supplements.json`` names, for what a build actually froze,
the upstream texts to add from ``third_party/``. The licence collector applies
it and stops the build when a listed component has changed version, when
OpenCV reports a built-in part or builds a module that has no entry, or when
a Rust library's list of crate licences has a gap that no recorded text fills.
"""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "third_party"
MANIFEST = REFERENCE / "notice-supplements.json"
CRATE_NOTICES = REFERENCE / "notices/conda"
# A notice shorter than this only points at a licence kept somewhere else.
POINTER_SIZE = 256
# Lines of OpenCV's build summary that are always about third-party code.
BUILT_IN_KEYS = {"3rdparty dependencies", "Custom HAL", "Intel IPP", "Intel IPP IW", "Eigen", "Built-in Unicode font",
                 "DNN MLAS"}
COPYLEFT = re.compile(r"\b(MPL|LGPL|GPL|AGPL|EPL|CDDL|OSL|EUPL)\b")
# Lines of a Qt notice file that name the binaries its records cover.
QT_LIBRARIES = "Libraries covered:"
QT_PLUGINS = "Plugins covered:"


def load(path=MANIFEST):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _same_package(first, second):
    return re.sub(r"[-_.]+", "-", first.lower()) == re.sub(r"[-_.]+", "-", second.lower())


def destination(reference_path):
    """Where a reference file goes inside a package's ``supplements`` folder."""
    parts = Path(reference_path).parts
    if parts[0] == "notices":
        parts = parts[1:]
        if len(parts) > 1 and parts[0] in {"macos", "conda", "linux", "windows"}:
            parts = parts[1:]
        return Path(*parts)
    return Path(parts[-1])


def package_supplements(name, version, shipped, manifest=None):
    """Reference files to add to one Python package's notices."""
    manifest = load() if manifest is None else manifest
    files = []
    for entry in manifest["python_packages"]:
        if not _same_package(entry["name"], name):
            continue
        ships = entry.get("ships")
        if ships and not any(re.search(ships, str(item).replace("\\", "/")) for item in shipped):
            continue
        if entry["version"] != version:
            raise RuntimeError(
                f"{name} {version} needs its extra licence texts checked. {entry['why']} "
                f"The recorded texts are for version {entry['version']}: confirm them against the new "
                "version and update third_party/notice-supplements.json.")
        files.extend(entry["files"])
    return files


def python_supplements(version, manifest=None):
    """Reference files for the third-party code compiled into Python itself."""
    entry = (load() if manifest is None else manifest)["python"]
    if entry["version"] != version:
        raise RuntimeError(
            f"Python {version} needs its extra licence texts checked. {entry['why']} The recorded texts "
            f"are for Python {entry['version']}: take Doc/license.rst and the HACL* header from the new "
            "version's source and update third_party/notice-supplements.json.")
    return list(entry["files"])


def built_in_lines(build_information):
    """Lines of OpenCV's build summary that name code compiled into OpenCV."""
    found = []
    for line in build_information.splitlines():
        key, separator, value = line.strip().partition(":")
        key, value = key.strip(), value.strip()
        if not separator or not value:
            continue
        if key in BUILT_IN_KEYS:
            # "NO", or "NO (no ASM compiler available for AMD64)".
            if not re.match(r"NO\b", value):
                found.append(f"{key}: {value}")
        elif re.match(r"(build|builtin)\b", value) or re.search(r"Built-In|built-in|with Intel ITT", value):
            found.append(f"{key}: {value}")
    return found


def opencv_version(build_information):
    """The OpenCV version that a build summary is for."""
    match = re.search(r"General configuration for OpenCV (\d+(?:\.\d+)+)", build_information)
    return match[1] if match else None


def built_modules(build_information):
    """The modules that OpenCV's build summary lists as built."""
    match = re.search(r"^[ \t]*To be built:[ \t]*(.*)$", build_information, re.MULTILINE)
    return match[1].split() if match else None


def _opencv_entries(build_information, manifest):
    """The recorded entries that apply to one build of OpenCV."""
    applied = []
    for line in built_in_lines(build_information):
        entries = [entry for entry in manifest["opencv_built_in"] if re.fullmatch(entry["line"], line)]
        if not entries:
            raise RuntimeError(
                f"OpenCV reports a built-in part with no recorded licence text: \"{line}\". "
                "Add its upstream notice under third_party/notices and an entry for this line "
                "to third_party/notice-supplements.json.")
        applied.extend(entries)
    recorded = manifest["opencv_modules"]
    version, modules = opencv_version(build_information), built_modules(build_information)
    if version is None or modules is None:
        raise RuntimeError(
            "OpenCV's build summary does not state its version and the modules it built, so the licences "
            f"of the third-party code inside its modules cannot be chosen. {recorded['why']}")
    if version != recorded["version"]:
        raise RuntimeError(
            f"OpenCV {version} needs the licences of the third-party code inside its modules checked. "
            f"{recorded['why']} The recorded entries are for OpenCV {recorded['version']}: compare every "
            "ocv_install_3rdparty_licenses call and every licence file under modules/ in the new source, "
            "and update opencv_modules in third_party/notice-supplements.json.")
    checked = {entry["module"] for entry in recorded["modules"]} | set(recorded["no_separate_notice"])
    unchecked = [module for module in modules if module not in checked]
    if unchecked:
        raise RuntimeError(
            f"OpenCV builds a module that has not been checked for third-party licence files: {', '.join(unchecked)}. "
            "Look for them in that module's source, then add the module to opencv_modules in "
            "third_party/notice-supplements.json.")
    for module in modules:
        applied.extend(entry for entry in recorded["modules"] if entry["module"] == module
                       and ("when" not in entry or re.search(entry["when"], build_information)))
    return applied


def opencv_supplements(build_information, manifest=None):
    """Reference files for the third-party code compiled into OpenCV.

    Some parts are named by a line of the build summary, and others are
    inside a module and go wherever that module is built.
    """
    manifest = load() if manifest is None else manifest
    files = []
    for entry in _opencv_entries(build_information, manifest):
        files.extend(file for file in entry["files"] if file not in files)
    return files


def opencv_installed_gaps(build_information, installed, manifest=None):
    """Licence files that a built OpenCV installs and no applied entry accounts for.

    A Conda OpenCV package installs the licence of each third-party part its
    build compiled in. Comparing that list with the entries that applied
    shows a part that the build summary and the module list did not reveal.
    """
    manifest = load() if manifest is None else manifest
    covered = {name for entry in _opencv_entries(build_information, manifest) for name in entry.get("installed", ())}
    return sorted(set(installed) - covered)


def from_source(name, manifest=None):
    """The entry for a Conda package whose own licence folder is not enough."""
    manifest = load() if manifest is None else manifest
    return manifest["conda_from_source"].get(name)


def crates(text):
    """Every crate in a THIRDPARTY.yml written by cargo-bundle-licenses."""
    found, crate = [], None
    for line in text.splitlines():
        if match := re.match(r"^- package_name: (.*)$", line):
            crate = {"name": match[1].strip().strip("'\""), "version": None, "license": "", "repository": "", "missing": []}
            found.append(crate)
        elif crate is None:
            continue
        elif match := re.match(r"^  package_version: (.*)$", line):
            crate["version"] = match[1].strip().strip("'\"")
        elif match := re.match(r"^  repository: (.*)$", line):
            crate["repository"] = match[1].strip().strip("'\"")
        elif match := re.match(r"^  license: (.*)$", line):
            crate["license"] = match[1].strip().strip("'\"")
        elif match := re.match(r"^  - license: (.*)$", line):
            crate["current"] = match[1].strip().strip("'\"")
        elif re.match(r"^    text: NOT FOUND\s*$", line):
            crate["missing"].append(crate.get("current", crate["license"]))
    for crate in found:
        crate.pop("current", None)
    return found


def crate_gaps(text):
    """Crates whose licence text the list records as not found."""
    return [crate for crate in crates(text) if crate["missing"]]


def copyleft_only(expression):
    """True when every alternative of a licence expression is a copyleft licence."""
    alternatives = [part for part in re.split(r"\s+OR\s+|/", expression.strip("() ")) if part.strip()]
    return bool(alternatives) and all(COPYLEFT.search(part) for part in alternatives)


def crate_heading(name, version):
    return f"=== {name} {version} ==="


def crate_supplement(package, version, thirdparty_text, folder=CRATE_NOTICES):
    """The recorded texts that fill the gaps in one package's crate list."""
    gaps = crate_gaps(thirdparty_text)
    if not gaps:
        return None
    supplement = Path(folder) / f"{package}-{version}-crate-licenses.txt"
    recorded = supplement.read_text(encoding="utf-8").splitlines() if supplement.is_file() else []
    absent = [f"{crate['name']} {crate['version']}" for crate in gaps
              if crate_heading(crate["name"], crate["version"]) not in recorded]
    if absent:
        raise RuntimeError(
            f"{package} {version} lists Rust crates without their licence text: {', '.join(absent)}. "
            f"Run scripts/recover_conda_crate_licenses.py on its THIRDPARTY.yml to write {supplement.name}.")
    return supplement


def qt_covered(text):
    """The libraries and plugins that a recovered notice file says it covers."""
    covered = set()
    for line in text.splitlines():
        for label in (QT_LIBRARIES, QT_PLUGINS):
            if line.startswith(label):
                covered.update(line[len(label):].split())
    return covered


def embedded_supplement(package, version, binary, manifest=None, reference=REFERENCE):
    """The notices recovered from a Conda package's source that its own files lack.

    Each recorded file lists the libraries it covers. Qt's covers Qt Base
    only, so a frozen binary from any other part of Qt stops the build.
    """
    manifest = load() if manifest is None else manifest
    entry = manifest["conda_embedded"].get(package)
    if not entry:
        return None
    supplement = Path(reference) / entry["file"]
    if entry["version"] != version or not supplement.is_file():
        raise RuntimeError(
            f"{package} {version} needs the notices recovered from its source. {entry['why']} The recorded file "
            f"is for version {entry['version']}: run {entry['recover']} on the retained source of the new "
            "version and update third_party/notice-supplements.json.")
    name = Path(str(binary).replace("\\", "/")).name.split(".")[0]
    # Linux names a library libQt6Core.so.6 and a plugin libqxcb.so.
    names = {name, name[3:] if name.startswith("lib") else name}
    if not names & qt_covered(supplement.read_text(encoding="utf-8")):
        raise RuntimeError(
            f"{binary} belongs to {package} but is not among the libraries that {supplement.name} "
            f"covers. {entry['why']} Record the notices for the part of {package} it comes from.")
    return supplement
