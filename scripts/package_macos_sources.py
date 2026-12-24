"""Package the retained Mac native sources, recipes and replacement inputs, and the app's notices."""
import json
import zipfile
from native_runtime import PROFILE, ROOT, digest, load_profile
from prepare_license_sources import fetch_source
from release_archive import REBUILD_GUIDES, ReleaseArchive, recipe_files, source_index, write_notices
from release_sources import release_sources


def main():
    version = json.loads((ROOT / "desktop/package.json").read_text())["version"]
    profile = load_profile()
    root = PROFILE.parent
    inputs = root / "sources"
    manifest = json.loads((ROOT / "third_party/macos-native-sources.json").read_text())
    for entry in manifest["sources"] + [manifest["pillow_wheel"]]:
        if digest(inputs / entry["filename"]) != entry["sha256"]:
            raise ValueError(f"Source input changed: {entry['filename']}")
    source_manifest = json.loads((ROOT / "third_party/source-manifest.json").read_text())
    for entry in source_manifest["sources"]:
        if entry["name"] in {"zeroconf", "pillow"}:
            fetch_source(entry, inputs)
    resources = ROOT / "dist/mac-arm64/OpenScope.app/Contents/Resources"
    if not resources.is_dir():
        raise ValueError("Build and verify the Mac app before packaging its sources and notices")
    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    target = output / f"OpenScope-{version}-mac-arm64-third-party-sources.zip"
    with ReleaseArchive(target, zipfile.ZIP_STORED) as archive:
        archive.add_text("README.md", source_index(version, "mac", [
            ("native/sources/", "Source archives the native libraries were built from, KleidiCV as OpenCV's build downloads it, and the original Pillow wheel whose image libraries were replaced"),
            ("native/notices/", "Licence files taken from those source archives"),
            ("native/native-runtime.json", "Hashes of the Python, OpenSSL and zlib libraries built for the app, with their sources and notices, and of the rebuilt OpenCV and Pillow wheels that hold the media libraries"),
            ("native/commands-all.json", "The build commands that were run, in order, up to the OpenCV wheel. The Pillow repair and the final checks that follow are `scripts/repair_macos_pillow.py` and `scripts/finalize_macos_native.py`"),
            ("electron/", "Source of the separately licensed parts of the Electron shell: its FFmpeg library (LGPL) at the revision Chromium pins, the Symphonia audio decoders (MPL) as Chromium vendors them, and Electron's own source with its patches and build settings"),
            ("scripts/", "The build and packaging scripts"),
            ("third_party/", "Pinned source lists, patches and reference licence texts"),
            ("docs/", "Build and licensing guides"),
            ("backend/", "The lists of Python packages, with pinned versions, that the backend is built with"),
        ]))
        archive.add_tree(inputs, "native/sources")
        archive.add_tree(root / "notices", "native/notices")
        for file, name in release_sources("mac"):
            archive.add(file, name)
        for file in [PROFILE, *sorted(root.glob("commands*.json"))]:
            archive.add(file, "native/" + file.name)
        for file, name in recipe_files("mac", profile):
            archive.add(file, name)
        for name in (*REBUILD_GUIDES, "backend/requirements.txt", "backend/packaging/requirements-build.txt"):
            archive.add(ROOT / name, name)
    write_notices(output / f"OpenScope-{version}-mac-arm64-notices.zip", resources)
    print("Prepared", target)


if __name__ == "__main__":
    main()
