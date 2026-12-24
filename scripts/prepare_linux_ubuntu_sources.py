"""Download the exact Ubuntu source packages for the system libraries in the Linux build.

A few libraries in the Linux app come from the build machine's Ubuntu packages,
not from Conda. This reads them from the build's native inventory, finds the
matching source packages in Ubuntu's signed source indexes, and downloads them
with their distribution patches. The indexes are kept in a private folder
under build/: the machine's own APT configuration is not changed and no
administrator rights are needed.

Run it on the Ubuntu build machine after building the app and before
package_linux_sources.py.
"""
import argparse
import json
from pathlib import Path
import subprocess

from native_runtime import ROOT
from prepare_license_sources import fetch_source
from review_license_sources import native_sources, ubuntu_manifest

WORK = ROOT / "build/licensing/linux-x64"
MANIFEST = WORK / "ubuntu-source-manifest.json"
SOURCES = ROOT / "build/license-sources/ubuntu"
POCKETS = (("http://archive.ubuntu.com/ubuntu", ""), ("http://archive.ubuntu.com/ubuntu", "-updates"),
           ("http://security.ubuntu.com/ubuntu", "-security"))


def codename(os_release):
    """The Ubuntu release name, such as noble, from the text of /etc/os-release."""
    values = dict(line.split("=", 1) for line in os_release.splitlines() if "=" in line)
    name = values.get("VERSION_CODENAME", "").strip('"')
    if values.get("ID", "").strip('"') != "ubuntu" or not name:
        raise RuntimeError("This step reads Ubuntu's source indexes, so it has to run on the Ubuntu build machine")
    return name


def source_list(release):
    return "".join(f"deb-src {url} {release}{pocket} main universe\n" for url, pocket in POCKETS)


def refresh_indexes(apt, release):
    """Fetch the signed source indexes into a private folder; any failure stops here."""
    for folder in ("lists/partial", "cache/archives/partial"):
        (apt / folder).mkdir(parents=True, exist_ok=True)
    listing = apt / "sources.list"
    listing.write_text(source_list(release))
    subprocess.run(["apt-get", "-o", f"Dir::Etc::sourcelist={listing}", "-o", "Dir::Etc::sourceparts=-",
                    "-o", f"Dir::State::lists={apt / 'lists'}", "-o", f"Dir::Cache={apt / 'cache'}",
                    "-o", "Debug::NoLocking=1", "-o", "APT::Update::Error-Mode=any", "update"], check=True)
    return listing


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--inventory", type=Path, default=ROOT / "build/THIRD_PARTY_LICENSES/native-inventory.json")
    args = parser.parse_args()
    if not args.inventory.is_file():
        parser.error("Build the Linux app first; its native inventory says which system libraries it bundles")
    packages = [package for package in native_sources(json.loads(args.inventory.read_text()))
                if package["kind"] == "debian-package"]
    apt = (WORK / "apt").resolve()
    listing = refresh_indexes(apt, codename(Path("/etc/os-release").read_text()))
    manifest = ubuntu_manifest(packages, listing, apt / "lists")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    SOURCES.mkdir(parents=True, exist_ok=True)
    for entry in manifest["sources"]:
        fetch_source(entry, SOURCES)
    for package in packages:
        print(f"{package['source_package']} {package['source_version']}: source for {len(package['binaries'])} bundled libraries")
    print(f"Prepared {len(manifest['sources'])} Ubuntu source files in {SOURCES.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
