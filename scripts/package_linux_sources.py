"""Package the verified Linux native sources and recipes, and the app's notices."""
import argparse
import json
from pathlib import Path
import zipfile
from native_runtime import ROOT, PROFILE, checked_file, digest, load_profile
from prepare_license_sources import fetch_source
from prepare_linux_ubuntu_sources import MANIFEST as UBUNTU_MANIFEST, SOURCES as UBUNTU_SOURCES
from release_archive import REBUILD_GUIDES, ReleaseArchive, recipe_files, source_index, write_notices
from release_sources import check_crate_sources, load as load_release_sources, release_sources


def main():
    version = json.loads((ROOT / "desktop/package.json").read_text())["version"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ubuntu-manifest", type=Path, default=UBUNTU_MANIFEST,
                        help="written by prepare_linux_ubuntu_sources.py")
    parser.add_argument("--ubuntu-sources", type=Path, default=UBUNTU_SOURCES)
    args = parser.parse_args()
    profile = load_profile()
    build = ROOT / "build"
    native_manifest = json.loads((ROOT / "third_party/macos-native-sources.json").read_text())
    ffmpeg, = [item for item in native_manifest["sources"] if item["directory"] == "ffmpeg-8.1.3"]
    if digest(build / "native-security/sources" / ffmpeg["filename"]) != ffmpeg["sha256"]:
        raise ValueError("FFmpeg source archive changed")
    notices = build / "THIRD_PARTY_LICENSES"
    inventory = json.loads((notices / "native-inventory.json").read_text())
    if inventory["unresolved_notices"]:
        raise ValueError("Resolve native notices before preparing release assets")
    required = {(item["owner"]["source_package"], item["owner"]["source_version"])
                for item in inventory["binaries"] if item.get("owner", {}).get("kind") == "debian-package"}
    if not args.ubuntu_manifest.is_file():
        raise ValueError("Run scripts/prepare_linux_ubuntu_sources.py before packaging the Linux sources")
    explicit = build / "conda-explicit.txt"
    if not explicit.is_file():
        raise ValueError("Record the runtime's packages first: "
                         "conda list --prefix build/native-conda --explicit > build/conda-explicit.txt")
    manifest = json.loads(args.ubuntu_manifest.read_text())
    selected = [item for item in manifest["sources"] if (item["name"], item["version"]) in required]
    if {(item["name"], item["version"]) for item in selected} != required:
        raise ValueError("Ubuntu source manifest does not cover the actual native inventory")
    for item in selected:
        if digest(args.ubuntu_sources / item["filename"]) != item["sha256"]:
            raise ValueError(f"Ubuntu source checksum mismatch: {item['filename']}")
    evidence = json.loads((build / "conda-source-notices.json").read_text())
    for receipt, entry in evidence.items():
        if digest(build / "native-conda/conda-meta" / receipt) != entry["record_sha256"]:
            raise ValueError(f"Conda source receipt changed: {receipt}")
        for item in entry["sources"] + entry["notices"]:
            checked_file(build, item)
    check_crate_sources(load_release_sources(), notices, "linux")
    python_sources = build / "python-license-sources"
    python_sources.mkdir(exist_ok=True)
    manifest = json.loads((ROOT / "third_party/source-manifest.json").read_text())
    zeroconf, = [item for item in manifest["sources"] if item["name"] == "zeroconf"]
    fetch_source(zeroconf, python_sources)
    resources = ROOT / "dist/linux-unpacked/resources"
    if not resources.is_dir():
        raise ValueError("Build the Linux app before packaging its sources and notices")
    output = ROOT / "dist"
    target = output / f"OpenScope-{version}-linux-x64-third-party-sources.zip"
    with ReleaseArchive(target, zipfile.ZIP_STORED) as archive:
        archive.add_text("README.md", source_index(version, "linux", [
            ("build/conda-sources/", "For each native Conda package that needs it: the source archive, the package's build recipe, its install record and the licence files found in the source"),
            ("build/python-license-sources/", "Source of the LGPL Python package zeroconf"),
            ("build/release-sources/", "Source of MPL-licensed code compiled into another library: Eigen, in OpenCV"),
            ("electron/", "Source of the separately licensed parts of the Electron shell: its FFmpeg library (LGPL) at the revision Chromium pins, the Symphonia audio decoders (MPL) as Chromium vendors them, and Electron's own source with its patches and build settings"),
            ("build/native-security/", "The FFmpeg source archive the runtime's FFmpeg was rebuilt from, and the build commands that were run"),
            ("build/conda-explicit.txt", "Exact address of every Conda package in the runtime"),
            ("build/native-runtime.json", "Hashes of the runtime's interpreter, install records and recipes"),
            ("build/conda-source-notices.json", "Hashes linking each install record to its source archive and notices"),
            ("ubuntu/", "Ubuntu source packages for the system libraries bundled in the app, listed in `ubuntu-source-manifest.json`"),
            ("scripts/", "The build and packaging scripts"),
            ("third_party/", "The runtime definition, pinned source lists and reference licence texts"),
            ("docs/", "Build and licensing guides"),
            ("backend/", "The lists of Python packages, with pinned versions, that the backend is built with"),
        ]))
        archive.add_tree(build / "conda-sources", "build/conda-sources")
        archive.add_tree(python_sources, "build/python-license-sources")
        for file, name in release_sources("linux"):
            archive.add(file, name)
        for file, name in recipe_files("linux", profile):
            archive.add(file, name)
        for name in (*REBUILD_GUIDES, "backend/requirements.txt", "backend/packaging/requirements-conda.txt"):
            archive.add(ROOT / name, name)
        for file in [PROFILE, build / "conda-source-notices.json", explicit,
                     build / "native-security/commands-linux-ffmpeg.json",
                     build / "native-security/sources/ffmpeg-8.1.3.tar.xz"]:
            archive.add(file, file.relative_to(ROOT).as_posix())
        archive.add_json("ubuntu-source-manifest.json", {"sources": selected})
        for item in selected:
            archive.add(args.ubuntu_sources / item["filename"], "ubuntu/" + item["filename"])
    write_notices(output / f"OpenScope-{version}-linux-x64-notices.zip", resources)
    print("Prepared Linux source and notice archives")


if __name__ == "__main__":
    main()
