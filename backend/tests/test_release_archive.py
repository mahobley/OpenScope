"""Release archives hold only what a reader needs and nothing about the builder."""
import importlib.util
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import sys
from types import SimpleNamespace
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGERS = ("package_macos_sources", "package_windows_sources", "package_linux_sources")


def load_script(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(ROOT / "scripts"))


@pytest.fixture
def archives():
    return load_script("release_archive")


@pytest.fixture
def mac_paths(archives):
    return archives.machine_paths(PurePosixPath("/Users/builder/Code/OpenScope"), PurePosixPath("/Users/builder"))


@pytest.fixture
def windows_paths(archives):
    return archives.machine_paths(PureWindowsPath("C:/Users/builder/OpenScope-candidate"),
                                  PureWindowsPath("C:/Users/builder"))


@pytest.mark.parametrize("name,expected", [
    ("packaging-26.4/packaging/licenses/__pycache__/_spdx.cpython-312.pyc", True),
    ("reference/.DS_Store", True),
    ("build\\conda-sources\\Thumbs.db", True),
    ("third_party/README.md.orig", True),
    ("scripts/build_backend.py~", True),
    ("numpy-2.0.2/numpy-2.0.2.dist-info/LICENSE.txt", False),
    ("native/sources/ffmpeg-8.1.3.tar.xz", False),
    ("scripts/build_backend.py", False),
])
def test_by_products_are_told_from_content(archives, name, expected):
    assert archives.is_junk(name) is expected


def test_checkout_and_home_are_replaced_in_text_records(archives, mac_paths):
    record = json.dumps({"cwd": "/Users/builder/Code/OpenScope/build/native-security/work",
                         "cache": "/Users/builder/Library/Caches/pip",
                         "project": "https://github.com/builder/openscope"}).encode()
    cleaned = json.loads(archives.scrub(record, mac_paths))
    assert cleaned == {"cwd": "<openscope>/build/native-security/work",
                       "cache": "<home>/Library/Caches/pip",
                       "project": "https://github.com/builder/openscope"}


def test_windows_paths_are_replaced_however_they_are_written(archives, windows_paths):
    receipt = json.dumps({"extracted_package_dir": "C:\\Users\\builder\\OpenScope-candidate\\build\\conda-pkgs\\zlib-1.3.2",
                          "link": {"source": "c:/users/BUILDER/openscope-candidate/build/conda-pkgs/zlib-1.3.2"},
                          "temp": "C:\\Users\\builder\\AppData\\Local\\Temp"}).encode()
    cleaned = archives.scrub(receipt, windows_paths)
    assert b"builder" not in cleaned.lower()
    assert json.loads(cleaned)["extracted_package_dir"] == "<openscope>\\build\\conda-pkgs\\zlib-1.3.2"
    assert json.loads(cleaned)["temp"] == "<home>\\AppData\\Local\\Temp"


def test_binary_data_is_never_rewritten(archives, mac_paths):
    bytecode = b"\xcb\r\r\n\0\0\0\0/Users/builder/Code/OpenScope/x.py\0\xff\xfe"
    assert archives.scrub(bytecode, mac_paths) == bytecode


def test_a_short_home_folder_is_not_searched_for(archives):
    patterns = archives.machine_paths(PurePosixPath("/src/openscope"), PurePosixPath("/root"))
    assert [placeholder for _pattern, placeholder in patterns] == [b"<openscope>"]


def test_archive_leaves_out_by_products_and_machine_paths(archives, mac_paths, tmp_path):
    source = tmp_path / "source"
    (source / "pkg/__pycache__").mkdir(parents=True)
    (source / "pkg/LICENSE").write_text("Complete upstream notice")
    (source / "pkg/__pycache__/mod.cpython-312.pyc").write_bytes(b"\0/Users/builder/Code/OpenScope/mod.py")
    (source / ".DS_Store").write_bytes(b"\0\0\0\1Bud1")
    (source / "commands.json").write_text(json.dumps([{"cwd": "/Users/builder/Code/OpenScope/build"}]))
    target = tmp_path / "out.zip"
    with archives.ReleaseArchive(target, zipfile.ZIP_STORED, mac_paths) as archive:
        archive.add_tree(source, "native")
        assert archive.add(source / "pkg/LICENSE", "native/pkg/LICENSE") is False  # already present
        archive.add_json("manifest.json", {"root": "/Users/builder/Code/OpenScope"})
    with zipfile.ZipFile(target) as written:
        assert sorted(written.namelist()) == ["manifest.json", "native/commands.json", "native/pkg/LICENSE",
                                              "rewritten-records.json"]
        assert json.loads(written.read("native/commands.json")) == [{"cwd": "<openscope>/build"}]
        # A reader can tie the rewritten record to the hash kept for its original.
        assert json.loads(written.read("rewritten-records.json"))["records"] == [{
            "path": "native/commands.json",
            "original_sha256": hashlib.sha256((source / "commands.json").read_bytes()).hexdigest(),
            "archived_sha256": hashlib.sha256(written.read("native/commands.json")).hexdigest()}]
        assert json.loads(written.read("manifest.json")) == {"root": "<openscope>"}
        assert written.read("native/pkg/LICENSE") == b"Complete upstream notice"
    assert archives.archive_problems(target, mac_paths) == []


def test_archive_naming_the_build_machine_is_removed_and_refused(archives, mac_paths, tmp_path):
    binary = tmp_path / "library.bin"
    binary.write_bytes(b"\0\1\2" + b"/Users/builder/Code/OpenScope/build/prefix" + b"\xff")
    target = tmp_path / "out.zip"
    with pytest.raises(ValueError, match=r"out\.zip was not written(.|\n)*library\.bin: names a folder on the build machine"):
        with archives.ReleaseArchive(target, zipfile.ZIP_STORED, mac_paths) as archive:
            archive.add(binary, "native/library.bin")
    assert not target.exists()


def test_finished_archive_is_checked_for_by_products_and_paths(archives, windows_paths, tmp_path):
    target = tmp_path / "handmade.zip"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("notices/pkg/__pycache__/mod.cpython-312.pyc", b"\0")
        archive.writestr("build/conda-meta/zlib.json", json.dumps({"dir": "C:\\Users\\builder\\OpenScope-candidate\\pkgs"}))
        archive.writestr("notices/LICENSE", "Complete upstream notice")
    assert archives.archive_problems(target, windows_paths) == [
        "notices/pkg/__pycache__/mod.cpython-312.pyc: build by-product",
        "build/conda-meta/zlib.json: names a folder on the build machine",
    ]
    with pytest.raises(ValueError, match="handmade.zip was not written"):
        archives.check_archive(target, windows_paths)
    assert not target.exists()


def test_a_machine_path_split_across_read_chunks_is_still_found(archives, mac_paths, tmp_path, monkeypatch):
    monkeypatch.setattr(archives, "SCAN_CHUNK", 64)
    monkeypatch.setattr(archives, "SCAN_OVERLAP", 48)
    target = tmp_path / "split.zip"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("record.bin", b"x" * 50 + b"/Users/builder/Code/OpenScope" + b"y" * 200)
    assert archives.archive_problems(target, mac_paths) == ["record.bin: names a folder on the build machine"]


def test_recipes_named_for_another_platform_are_left_out_unless_pinned(archives, tmp_path):
    for name in ("scripts/build_backend.py", "scripts/build_macos_native.py", "scripts/prepare_windows_runtime.py",
                 "scripts/finish_linux_runtime.py", "scripts/prepare_conda_sources.py",
                 "scripts/__pycache__/build_backend.cpython-312.pyc",
                 "third_party/macos-native-sources.json", "third_party/linux-runtime.yml",
                 "third_party/windows-runtime.yml", "third_party/licenses/LGPL-2.1.txt", "third_party/.DS_Store"):
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("content")
    # The Linux runtime rebuilds FFmpeg from the source pinned in the Mac list.
    profile = {"recipes": [{"path": "scripts/finish_linux_runtime.py"}, {"path": "third_party/linux-runtime.yml"},
                           {"path": "third_party/macos-native-sources.json"}]}
    assert [name for _file, name in archives.recipe_files("linux", profile, tmp_path)] == [
        "scripts/build_backend.py", "scripts/finish_linux_runtime.py", "scripts/prepare_conda_sources.py",
        "third_party/licenses/LGPL-2.1.txt", "third_party/linux-runtime.yml",
        "third_party/macos-native-sources.json"]
    assert [name for _file, name in archives.recipe_files("win", {"recipes": []}, tmp_path)] == [
        "scripts/build_backend.py", "scripts/prepare_conda_sources.py", "scripts/prepare_windows_runtime.py",
        "third_party/licenses/LGPL-2.1.txt", "third_party/windows-runtime.yml"]
    assert [name for _file, name in archives.recipe_files("mac", {"recipes": []}, tmp_path)] == [
        "scripts/build_backend.py", "scripts/build_macos_native.py", "third_party/licenses/LGPL-2.1.txt",
        "third_party/macos-native-sources.json"]


def test_every_real_recipe_a_platform_pins_is_packaged(archives):
    pinned = {"mac": "finalize_macos_native", "win": "prepare_windows_runtime", "linux": "finish_linux_runtime"}
    for platform, script in pinned.items():
        text = (ROOT / "scripts" / f"{script}.py").read_text()
        recipes = [{"path": name} for name in ("scripts/build_macos_native.py", "scripts/repair_macos_pillow.py",
                                               "scripts/finalize_macos_native.py", "scripts/finish_linux_runtime.py",
                                               "scripts/prepare_windows_runtime.py", "third_party/linux-runtime.yml",
                                               "third_party/windows-runtime.yml", "third_party/macos-native-sources.json",
                                               "third_party/patches/opencv-5.0-minimal-typing.patch")
                   if f'"{name}"' in text]
        assert recipes, script
        packaged = {name for _file, name in archives.recipe_files(platform, {"recipes": recipes})}
        assert {entry["path"] for entry in recipes} <= packaged
        assert "scripts/release_archive.py" in packaged and "scripts/collect_licenses.py" in packaged


def test_notices_archive_mirrors_the_app_and_writes_a_repeated_copy_once(archives, tmp_path):
    resources = tmp_path / "resources"
    licenses = resources / "licenses"
    backend = resources / "backend/THIRD_PARTY_LICENSES"
    for file, text in ((licenses / "LICENSING.md", "guide"), (licenses / "reference/licenses/LGPL-2.1.txt", "lgpl"),
                       (backend / "LICENSING.md", "guide"), (backend / "reference/licenses/LGPL-2.1.txt", "lgpl"),
                       (backend / "reference/README.md", "a different backend copy"),
                       (backend / "numpy-2.0.2/LICENSE.txt", "numpy terms"),
                       (backend / "packaging-26.4/packaging/licenses/__pycache__/_spdx.cpython-312.pyc", "bytecode")):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    target = archives.write_notices(tmp_path / "notices.zip", resources)
    with zipfile.ZipFile(target) as written:
        assert sorted(written.namelist()) == [
            "backend/THIRD_PARTY_LICENSES/numpy-2.0.2/LICENSE.txt",
            "backend/THIRD_PARTY_LICENSES/reference/README.md",
            "licenses/LICENSING.md",
            "licenses/reference/licenses/LGPL-2.1.txt",
        ]


def test_notices_archive_needs_a_built_app(archives, tmp_path):
    with pytest.raises(ValueError, match="Packaged notices are missing"):
        archives.write_notices(tmp_path / "notices.zip", tmp_path / "resources")
    assert not (tmp_path / "notices.zip").exists()


def test_source_index_names_the_tag_and_explains_the_placeholders(archives, tmp_path):
    text = archives.source_index("0.2.0", "win", [("build/conda-sources/", "Source archives")], tmp_path)
    assert text.startswith("# OpenScope 0.2.0 third-party sources: Windows x64\n")
    assert "tag `v0.2.0`." in text  # no commit outside a checkout
    assert "| `build/conda-sources/` | Source archives |" in text
    assert "`<openscope>`" in text and "`<home>`" in text


def test_an_archive_with_nothing_rewritten_has_no_list_of_rewritten_records(archives, mac_paths, tmp_path):
    (tmp_path / "LICENSE").write_text("Complete upstream notice")
    with archives.ReleaseArchive(tmp_path / "out.zip", zipfile.ZIP_STORED, mac_paths) as archive:
        archive.add(tmp_path / "LICENSE", "LICENSE")
    with zipfile.ZipFile(tmp_path / "out.zip") as written:
        assert written.namelist() == ["LICENSE"]


def test_source_index_says_when_the_checkout_is_not_the_commit_it_names(archives, tmp_path, monkeypatch):
    monkeypatch.setattr(archives, "source_commit", lambda _root: "abc1234")
    monkeypatch.setattr(archives, "uncommitted_changes", lambda _root: False)
    assert "Not a release build" not in archives.source_index("0.2.0", "win", [], tmp_path)
    monkeypatch.setattr(archives, "uncommitted_changes", lambda _root: True)
    text = archives.source_index("0.2.0", "win", [], tmp_path)
    assert "(commit `abc1234`).\n\n**Not a release build.** This archive was made from a checkout with changes" in text
    assert "`rewritten-records.json`" in text


def test_package_folders_named_licenses_contribute_notices_not_code(tmp_path):
    collector = load_script("collect_licenses")
    installed = tmp_path / "site-packages"
    files = ["packaging/licenses/__init__.py", "packaging/licenses/_spdx.py",
             "packaging/licenses/__pycache__/_spdx.cpython-312.pyc", "packaging/licenses/data/licenses.json",
             "packaging-26.4.dist-info/licenses/LICENSE.APACHE",
             "packaging-26.4.dist-info/licenses/native-sources.json", "packaging/LICENSE.APACHE"]
    for name in files:
        (installed / name).parent.mkdir(parents=True, exist_ok=True)
        (installed / name).write_text("the same notice" if name.endswith("LICENSE.APACHE") else name)
    dist = SimpleNamespace(metadata={"Name": "packaging", "License-Expression": "Apache-2.0 OR BSD-2-Clause"},
                           version="26.4", files=[PurePosixPath(name) for name in files],
                           read_text=lambda _: "Name: packaging", locate_file=lambda item: installed / item)
    (tmp_path / "out").mkdir()
    result = collector.package_notices(dist, tmp_path / "out")
    # A record that the wheel files with its own licences is kept. A second,
    # identical copy of a notice elsewhere in the package is not.
    assert result["license_files"] == [str(Path("packaging-26.4/packaging-26.4.dist-info/licenses", name))
                                       for name in ("LICENSE.APACHE", "native-sources.json")]
    assert not list((tmp_path / "out").rglob("*.py")) and not list((tmp_path / "out").rglob("*.pyc"))
    assert not list((tmp_path / "out").rglob("licenses.json"))


@pytest.mark.parametrize("script", PACKAGERS)
def test_every_packager_writes_through_the_checked_archive(script):
    text = (ROOT / "scripts" / f"{script}.py").read_text()
    assert "ReleaseArchive(" in text and "write_notices(" in text
    # A ZIP opened directly would skip the by-product and machine-path checks.
    assert "zipfile.ZipFile(" not in text
    # Whole folders of documents are not swept in; only the two rebuild guides.
    assert "REBUILD_GUIDES" in text and 'ROOT / "docs"' not in text and "RELEASE_STATUS" not in text


def test_only_the_rebuild_guides_are_packaged(archives):
    assert archives.REBUILD_GUIDES == ("docs/BUILD.md", "docs/LICENSING.md")
    for name in archives.REBUILD_GUIDES:
        assert (ROOT / name).is_file()


def test_ubuntu_sources_come_from_the_build_machines_own_release():
    ubuntu = load_script("prepare_linux_ubuntu_sources")
    release = ubuntu.codename('NAME="Ubuntu"\nID=ubuntu\nVERSION_CODENAME=noble\n')
    assert release == "noble"
    lines = ubuntu.source_list(release).splitlines()
    assert lines == ["deb-src http://archive.ubuntu.com/ubuntu noble main universe",
                     "deb-src http://archive.ubuntu.com/ubuntu noble-updates main universe",
                     "deb-src http://security.ubuntu.com/ubuntu noble-security main universe"]
    # Another distribution's indexes would not hold the installed packages' sources.
    with pytest.raises(RuntimeError, match="Ubuntu build machine"):
        ubuntu.codename("ID=debian\nVERSION_CODENAME=trixie\n")


def test_ubuntu_index_refresh_is_private_and_stops_on_any_failure(tmp_path, monkeypatch):
    ubuntu = load_script("prepare_linux_ubuntu_sources")
    calls = []
    monkeypatch.setattr(ubuntu.subprocess, "run", lambda command, **options: calls.append((command, options)))
    listing = ubuntu.refresh_indexes(tmp_path / "apt", "noble")
    (command, options), = calls
    assert listing == tmp_path / "apt/sources.list" and listing.read_text() == ubuntu.source_list("noble")
    assert options == {"check": True} and command[0] == "apt-get" and command[-1] == "update"
    assert f"Dir::Etc::sourcelist={listing}" in command and "Dir::Etc::sourceparts=-" in command
    assert f"Dir::State::lists={tmp_path / 'apt/lists'}" in command and "APT::Update::Error-Mode=any" in command
