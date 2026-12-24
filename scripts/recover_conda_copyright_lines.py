"""Write the copyright notices found in a Conda package's source files.

Some libraries state their licence in one file and name their copyright
holders only at the top of each source file. Licences such as the BSD ones
ask for those notices to accompany the binary, so they are collected here
from the source the library was built from.

Usage:
  python scripts/recover_conda_copyright_lines.py libuuid 2.42.4 \\
    build/conda-sources/v2.42.4.tar.gz libuuid/src --libraries uuid \\
    --url https://github.com/util-linux/util-linux/archive/refs/tags/v2.42.4.tar.gz
"""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import tarfile

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ROOT / "third_party/notices/conda"
# Code and the other inputs a library is built from, such as its symbol-version script.
SOURCE_SUFFIXES = {".c", ".h", ".cc", ".cpp", ".hpp", ".S", ".s", ".asm", ".sym", ".map"}
# "Copyright (C) 1996 Name" or "Copyright 2011-2017 Name", not the word inside licence terms.
NOTICE = re.compile(r"^[\s/*#;-]*(Copyright\s+(?:\([Cc]\)|©)?\s*\d{4}.*?)[\s*/]*$")


def copyright_notices(archive_path, folder):
    """Each copyright notice in the source files under folder, with the files that carry it."""
    folder = PurePosixPath(folder.strip("/"))
    found = {}
    with tarfile.open(archive_path) as archive:
        for member in archive:
            # The archive's own top folder, such as util-linux-2.42.4, is not part of the path.
            inner = PurePosixPath(*PurePosixPath(member.name).parts[1:])
            if not member.isfile() or inner.suffix not in SOURCE_SUFFIXES or folder not in inner.parents:
                continue
            text = archive.extractfile(member).read().decode("utf-8", "replace")
            for line in text.splitlines():
                match = NOTICE.match(line)
                if match:
                    files = found.setdefault(" ".join(match[1].split()), [])
                    name = inner.relative_to(folder).as_posix()
                    if name not in files:
                        files.append(name)
    if not found:
        raise ValueError(f"No copyright notices found under {folder} in {Path(archive_path).name}")
    return {notice: sorted(files) for notice, files in sorted(found.items())}


def recover(package, version, archive_path, folder, libraries, url):
    archive_path = Path(archive_path)
    with archive_path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    lines = [
        f"Copyright notices in the source files of {package} {version}",
        "",
        f"The licence file of {package} states its terms without naming the copyright",
        "holders. Their notices are at the top of the individual source files and are",
        "reproduced here from the source the library was built from. The licence",
        "text itself is in the files beside this one.",
        "",
        f"Source archive: {archive_path.name}",
        url,
        f"SHA-256 {digest}",
        f"Folder in the source: {folder.strip('/')}",
        f"Libraries covered: {' '.join(libraries)}",
        "Written by scripts/recover_conda_copyright_lines.py. Do not edit by hand.",
    ]
    for notice, files in copyright_notices(archive_path, folder).items():
        lines += ["", notice, "  " + ", ".join(files)]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("package")
    parser.add_argument("version")
    parser.add_argument("archive", type=Path, help="the source archive the Conda recipe names")
    parser.add_argument("folder", help="the library's folder inside the source, such as libuuid/src")
    parser.add_argument("--libraries", nargs="+", required=True,
                        help="the libraries built from that folder, named without lib or a suffix")
    parser.add_argument("--url", required=True, help="where the archive was downloaded from")
    args = parser.parse_args()
    target = NOTICES / f"{args.package}-{args.version}-copyright-lines.txt"
    target.write_text(recover(args.package, args.version, args.archive, args.folder, args.libraries, args.url),
                      encoding="utf-8")
    print(f"Wrote {target.relative_to(ROOT)}")
    print("SHA-256", hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
