"""Recover the Rust crate licence texts that a library's THIRDPARTY.yml lacks.

Conda's Rust libraries (librsvg, rav1e) ship a THIRDPARTY.yml listing every
crate compiled into them, written by cargo-bundle-licenses. Where a crate has
no licence file that tool recognises, the list says "NOT FOUND". This script
fetches each such crate from crates.io, checks it against the registry's
checksum, and writes the missing texts to
third_party/notices/conda/<package>-<version>-crate-licenses.txt, which the
licence collector then ships next to the list.

    python scripts/recover_conda_crate_licenses.py librsvg 2.62.4 path/to/THIRDPARTY.yml

Run it again whenever the collector reports a gap, then review and commit the
result.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tomllib
from urllib.request import Request, urlopen

from notice_supplements import CRATE_NOTICES, REFERENCE, crate_gaps, crate_heading

# Standard texts, for crates that ship no licence file. They are part of the
# reference folder that every set of notices carries.
STANDARD = {
    "MIT": ["licenses/conda/MIT.txt"],
    "Apache-2.0": ["licenses/Apache-2.0.txt"],
    "MPL-2.0": ["licenses/MPL-2.0.txt"],
    "NCSA": ["licenses/conda/NCSA.txt"],
    "LGPL-2.1-or-later": ["licenses/LGPL-2.1.txt"],
    "Apache-2.0 WITH LLVM-exception": ["licenses/Apache-2.0.txt", "licenses/conda/LLVM-exception.txt"],
}
# Words that only the named licence's text contains.
SIGNATURES = {
    "MIT": ("Permission is hereby granted, free of charge",),
    "Apache-2.0": ("Apache License", "Version 2.0"),
    "BSD-3-Clause": ("Redistribution and use in source and binary forms", "Neither the name"),
    "MPL-2.0": ("Mozilla Public License",),
    "NCSA": ("University of Illinois",),
    "LGPL-2.1-or-later": ("GNU LESSER GENERAL PUBLIC LICENSE",),
    "Apache-2.0 WITH LLVM-exception": ("Apache License", "LLVM"),
}
NOTICE_NAMES = ("LICENSE", "LICENCE", "COPYING", "COPYRIGHT", "NOTICE", "UNLICENSE")


def download(url):
    request = Request(url, headers={"User-Agent": "crate-licence-recovery (python-urllib)"})
    with urlopen(request, timeout=60) as response:
        return response.read()


def index_path(name):
    name = name.lower()
    if len(name) <= 2:
        return f"{len(name)}/{name}"
    if len(name) == 3:
        return f"3/{name[0]}/{name}"
    return f"{name[:2]}/{name[2:4]}/{name}"


def fetch_crate(name, version, cache):
    """The crate archive, checked against the checksum in the registry index."""
    target = cache / f"{name}-{version}.crate"
    if not target.is_file():
        target.write_bytes(download(f"https://static.crates.io/crates/{name}/{name}-{version}.crate"))
    listing = cache / f"{name}.index"
    if not listing.is_file():
        listing.write_bytes(download(f"https://index.crates.io/{index_path(name)}"))
    expected = [json.loads(line)["cksum"] for line in listing.read_text(encoding="utf-8").splitlines()
                if line.strip() and json.loads(line)["vers"] == version]
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    if expected != [actual]:
        target.unlink()
        raise ValueError(f"{name} {version} does not match the crates.io checksum")
    return target, actual


def crate_files(archive_path, name, version):
    """The crate's top-level notice files and the authors its Cargo.toml names."""
    root = f"{name}-{version}/"
    notices, authors = {}, []
    with tarfile.open(archive_path) as archive:
        for member in archive.getmembers():
            if not member.isfile() or not member.name.startswith(root):
                continue
            relative = member.name[len(root):]
            if relative == "Cargo.toml":
                package = tomllib.loads(archive.extractfile(member).read().decode("utf-8")).get("package", {})
                authors = [author for author in package.get("authors", []) if isinstance(author, str)]
            elif "/" not in relative and relative.upper().startswith(NOTICE_NAMES):
                notices[relative] = archive.extractfile(member).read().decode("utf-8", errors="replace")
    return notices, authors


def recover(package, version, thirdparty, cache):
    sections = []
    for crate in sorted(crate_gaps(thirdparty), key=lambda item: (item["name"], item["version"])):
        name, crate_version = crate["name"], crate["version"]
        archive, checksum = fetch_crate(name, crate_version, cache)
        notices, authors = crate_files(archive, name, crate_version)
        lines = [crate_heading(name, crate_version),
                 f"Declared licence: {crate['license']}",
                 f"Authors named in Cargo.toml: {', '.join(authors) if authors else 'none; see the repository'}",
                 f"Repository: {crate['repository'] or 'none given'}",
                 f"Source: https://static.crates.io/crates/{name}/{name}-{crate_version}.crate",
                 f"SHA-256: {checksum}"]
        written = set()
        for licence in crate["missing"]:
            if licence not in SIGNATURES:
                raise ValueError(f"{name} {crate_version}: no rule for the licence {licence}")
            matching = [file for file, text in sorted(notices.items())
                        if all(word in text for word in SIGNATURES[licence])]
            for file in matching:
                if file in written:
                    lines.append(f"{licence}: {file} from the crate, given above.")
                    continue
                written.add(file)
                lines += [f"{licence}: {file} from the crate:", "", notices[file].strip(), ""]
            if matching:
                continue
            if licence not in STANDARD:
                raise ValueError(f"{name} {crate_version}: no standard text recorded for {licence}")
            for reference in STANDARD[licence]:
                if not (REFERENCE / reference).is_file():
                    raise ValueError(f"Add the standard text third_party/{reference}, with its origin")
            places = " and ".join(f"reference/{reference}" for reference in STANDARD[licence])
            lines.append(f"{licence}: the crate ships no file with this text. The standard text is {places}.")
        sections.append("\n".join(lines))
    if not sections:
        raise ValueError("This THIRDPARTY.yml has no missing licence text")
    header = f"""Licence texts for Rust crates compiled into {package} {version}

The THIRDPARTY.yml that comes with {package} lists every crate compiled into it,
with each crate's licence text. For the crates below it records the text as
"NOT FOUND". Each crate was fetched from crates.io, at the address and SHA-256
given, to look for it. Where the crate ships the text, it is given here. Where
it ships none, the entry names the authors in the crate's Cargo.toml, its
repository, and the standard text of the licence declared there. A standard
text is a template: where it says "<year> <copyright holders>", read the
authors named in the entry. Paths that begin with reference/ are in the
reference folder of these notices.

THIRDPARTY.yml covers the library's whole dependency list. That can include
crates that are only built for other systems and are not in this package.

Written by scripts/recover_conda_crate_licenses.py.
"""
    return header + "\n" + "\n\n".join(sections) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("package", help="the Conda package name, such as librsvg")
    parser.add_argument("version", help="its version, such as 2.62.4")
    parser.add_argument("thirdparty", type=Path, help="the package's THIRDPARTY.yml")
    parser.add_argument("--cache", type=Path, default=Path(__file__).resolve().parents[1] / "build/crate-cache")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    text = recover(args.package, args.version, args.thirdparty.read_text(encoding="utf-8"), args.cache)
    target = CRATE_NOTICES / f"{args.package}-{args.version}-crate-licenses.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    print("Wrote", target)


if __name__ == "__main__":
    main()
