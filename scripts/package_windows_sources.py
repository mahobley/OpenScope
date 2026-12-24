"""Package the verified Windows Conda source recipes and the app's notices."""
import json
import sys
import zipfile

from native_runtime import PROFILE, ROOT, checked_file, digest, load_profile
from prepare_license_sources import fetch_source
from release_archive import REBUILD_GUIDES, ReleaseArchive, recipe_files, source_index, write_notices
from release_sources import check_crate_sources, load as load_release_sources, release_sources


def main():
    version = json.loads((ROOT / "desktop/package.json").read_text())["version"]
    profile = load_profile()
    if sys.platform != "win32" or profile.get("kind") != "conda":
        raise ValueError("Use the prepared Windows Conda runtime")
    build = ROOT / "build"
    notices = build / "THIRD_PARTY_LICENSES"
    inventory = json.loads((notices / "native-inventory.json").read_text())
    if inventory["unresolved_notices"]:
        raise ValueError("Resolve native notices before preparing release assets")
    evidence_path = build / "conda-source-notices.json"
    evidence = json.loads(evidence_path.read_text())
    required = {b["owner"]["name"] for b in inventory["binaries"]
                if b.get("owner", {}).get("kind") == "conda-package" and
                "GPL" in b["owner"].get("license", "")}
    retained = set()
    for receipt, entry in evidence.items():
        record = build / "native-conda/conda-meta" / receipt
        if digest(record) != entry["record_sha256"]:
            raise ValueError(f"Conda source receipt changed: {receipt}")
        retained.add(json.loads(record.read_text())["name"])
        for item in entry["sources"] + entry["notices"]:
            checked_file(build, item)
    if required - retained:
        raise ValueError(f"Missing required corresponding sources: {sorted(required - retained)}")
    check_crate_sources(load_release_sources(), notices, "win")
    python_sources = build / "python-license-sources"
    python_sources.mkdir(exist_ok=True)
    manifest = json.loads((ROOT / "third_party/source-manifest.json").read_text())
    zeroconf, = [item for item in manifest["sources"] if item["name"] == "zeroconf"]
    fetch_source(zeroconf, python_sources)
    resources = ROOT / "dist/win-unpacked/resources"
    if not resources.is_dir():
        raise ValueError("Build the Windows app before packaging its sources and notices")
    output = ROOT / "dist"
    target = output / f"OpenScope-{version}-win-x64-third-party-sources.zip"
    with ReleaseArchive(target, zipfile.ZIP_STORED) as archive:
        archive.add_text("README.md", source_index(version, "win", [
            ("build/conda-sources/", "For each native Conda package that needs it: the source archive, the package's build recipe, its install record and the licence files found in the source"),
            ("build/python-license-sources/", "Source of the LGPL Python package zeroconf"),
            ("build/release-sources/", "Source of MPL-licensed code compiled into other libraries: Eigen, in OpenCV, and five Rust crates, in librsvg"),
            ("electron/", "Source of the separately licensed parts of the Electron shell: its FFmpeg library (LGPL) at the revision Chromium pins, the Symphonia audio decoders (MPL) as Chromium vendors them, and Electron's own source with its patches and build settings"),
            ("build/conda-explicit.txt", "Exact address of every Conda package in the runtime"),
            ("build/native-conda/conda-meta/", "Conda's install record for every package in the runtime, each with the package's SHA-256"),
            ("build/native-runtime.json", "Hashes of the runtime's interpreter, install records and recipes"),
            ("build/conda-source-notices.json", "Hashes linking each install record to its source archive and notices"),
            ("scripts/", "The build and packaging scripts"),
            ("third_party/", "The runtime definition, pinned source lists and reference licence texts"),
            ("docs/", "Build and licensing guides"),
            ("backend/", "The lists of Python packages, with pinned versions, that the backend is built with"),
        ]))
        archive.add_tree(build / "conda-sources", "build/conda-sources")
        archive.add_tree(python_sources, "build/python-license-sources")
        for file, name in release_sources("win"):
            archive.add(file, name)
        for file, name in recipe_files("win", profile):
            archive.add(file, name)
        for name in (*REBUILD_GUIDES, "backend/requirements.txt", "backend/packaging/requirements-conda.txt"):
            archive.add(ROOT / name, name)
        for file in (PROFILE, evidence_path, build / "conda-explicit.txt"):
            archive.add(file, file.relative_to(ROOT).as_posix())
        for entry in profile["package_records"]:
            file = checked_file(build, entry)
            archive.add(file, file.relative_to(ROOT).as_posix())
    write_notices(output / f"OpenScope-{version}-win-x64-notices.zip", resources)
    print("Prepared Windows source and notice archives")


if __name__ == "__main__":
    main()
