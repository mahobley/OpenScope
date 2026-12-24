"""Licence texts that components leave out are added, and gaps stop the build."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tarfile
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "third_party"

MAC_BUILD = """
General configuration for OpenCV 5.0.0 =====================================
  OpenCV modules:
    To be built:                 core flann geometry highgui imgcodecs imgproc python3 videoio
    Disabled by dependency:      calib dnn features objdetect photo ptcloud stereo stitching video
  GUI:                           COCOA
  Other third-party libraries:
    3rdparty dependencies:       tegra_hal kleidicv_hal kleidicv kleidicv_thread
    ZLib:                        /checkout/build/native-security/prefix/lib/libz.dylib (ver 1.3.2)
  CMake build tool:              /checkout/build/native-security/tools/bin/ninja
  Trace:                         YES (built-in)
    Built-in Unicode font:       YES
    Lapack:                      YES (Apple -framework Accelerate)
    Eigen:                       NO
    Custom HAL:                  YES (carotene (ver 0.0.1) KleidiCV (ver 26.03))
    Flatbuffers:                 builtin/3rdparty (25.9.23)
  Python (for build):            /checkout/build/native-security/tools/bin/python
"""
CONDA_MODULES = (
    "alphamat bgsegm calib ccalib core cvv datasets dnn dnn_objdetect dnn_superres dpm face features flann freetype "
    "fuzzy gapi geometry hdf hfs highgui img_hash imgcodecs imgproc intensity_transform java line_descriptor ml "
    "objdetect optflow phase_unwrapping photo plot ptcloud python3 quality rapid reg rgbd saliency shape signal "
    "stereo stitching structured_light superres surface_matching text tracking video videoio videostab "
    "wechat_qrcode xfeatures2d ximgproc xobjdetect xphoto xstereo")
WINDOWS_BUILD = f"""
General configuration for OpenCV 5.0.0 =====================================
  OpenCV modules:
    To be built:                 {CONDA_MODULES}
    Disabled by dependency:      -
  GUI:                           QT6
    QT:                          YES (ver 6.11.3 )
    Built-in Unicode font:       YES
    3rdparty dependencies:
    JPEG:                        D:/bld/libopencv/_h_env/Library/lib/jpeg.lib (ver 80)
  Trace:                         YES (with Intel ITT(3.25.4))
    Intel IPP:                   2026.0.0 [2026.0.0]
           at:                   D:/bld/libopencv/work/build/3rdparty/ippicv/ippicv_win/icv
    Intel IPP IW:                sources (2026.0.0)
              at:                D:/bld/libopencv/work/build/3rdparty/ippicv/ippicv_win/iw
    Lapack:                      YES (Built-In libclapack)
    Eigen:                       YES (ver 5.0.1)
    Custom HAL:                  YES (ipp (ver 0.0.1))
    Protobuf:                    D:/bld/libopencv/_h_env/Library/bin/libprotobuf.dll (35.1.0)
    Flatbuffers:                 builtin/3rdparty (25.9.23)
"""
LINUX_INSTALLED = [
    "SoftFloat-COPYING.txt", "ade-LICENSE", "annoylib-LICENSE", "dlpack-LICENSE", "flatbuffers-LICENSE.txt",
    "fonts-Rubik_OFL.txt", "ippicv-EULA.txt", "ippicv-readme.htm", "ippicv-third-party-programs.txt",
    "ippiw-EULA.txt", "ippiw-support.txt", "ippiw-third-party-programs.txt", "ittnotify-BSD-3-Clause.txt",
    "ittnotify-GPL-2.0-only.txt", "mscr-chi_table_LICENSE.txt", "vasot-LICENSE.txt", "xfeatures2d-LICENSE.AKAZE",
    "xfeatures2d-LICENSE.KAZE"]
WINDOWS_INSTALLED = [name.replace("EULA.txt", "EULA.rtf") for name in LINUX_INSTALLED] + ["clapack-lapack_LICENSE"]
MODULE_NOTICES = {
    "opencv-5.0.0-SoftFloat-COPYING.txt", "opencv-5.0.0-Rubik_OFL.txt", "opencv-5.0.0-dlpack-LICENSE.txt",
    "opencv-5.0.0-highgui-Material-Readme.txt", "opencv-5.0.0-mscr-chi_table_LICENSE.txt",
    "opencv-5.0.0-annoy-LICENSE.txt", "opencv_contrib-5.0.0-xfeatures2d-LICENSE.KAZE",
    "opencv_contrib-5.0.0-xfeatures2d-LICENSE.AKAZE", "opencv_contrib-5.0.0-gapi-vasot-LICENSE.txt",
    "opencv_contrib-5.0.0-rgbd-LICENSE_KinectFusion.md", "opencv_contrib-5.0.0-surface_matching-PATENTS.txt",
    "opencv_contrib-5.0.0-wechat_qrcode-LICENSE", "opencv_contrib-5.0.0-cvv-LICENSE",
    "opencv_contrib-5.0.0-alphamat-nanoflann-LICENSE.txt"}
CRATE_LIST = """root_name: example
third_party_libraries:
- package_name: complete
  package_version: 1.0.0
  license: MIT
  licenses:
  - license: MIT
    text: |
      Permission is hereby granted
- package_name: gap
  package_version: '0.2.0'
  license: MIT OR Apache-2.0
  licenses:
  - license: MIT
    text: NOT FOUND
  - license: Apache-2.0
    text: NOT FOUND
- package_name: weak-copyleft
  package_version: 3.1.0
  license: MPL-2.0
  licenses:
  - license: MPL-2.0
    text: |
      Mozilla Public License
- package_name: choice
  package_version: 5.2.0
  license: MIT OR Apache-2.0 OR LGPL-2.1-or-later
  licenses:
  - license: MIT
    text: |
      Permission is hereby granted
"""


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
def supplements():
    return load_script("notice_supplements")


@pytest.fixture
def sources():
    return load_script("release_sources")


def test_every_reference_text_has_a_recorded_origin():
    recorded = {entry["path"] for entry in json.loads((REFERENCE / "license-origins.json").read_text(encoding="utf-8"))}
    present = {file.relative_to(REFERENCE).as_posix() for folder in ("licenses", "notices")
               for file in (REFERENCE / folder).rglob("*") if file.is_file() and file.name != ".DS_Store"}
    assert present == recorded


def test_every_supplement_names_reference_texts_that_exist(supplements):
    manifest = supplements.load()
    listed = [file for group in ("python_packages", "opencv_built_in") for entry in manifest[group]
              for file in entry["files"]]
    listed += [file for entry in manifest["opencv_modules"]["modules"] for file in entry["files"]]
    assert listed
    for file in listed:
        assert (REFERENCE / file).is_file(), file
    for file in manifest["python"]["files"]:
        assert (REFERENCE / file).is_file(), file
    for entry in manifest["conda_embedded"].values():
        assert (REFERENCE / entry["file"]).is_file() and (ROOT / entry["recover"]).is_file()
    for entry in ([manifest["python"]] + manifest["python_packages"] + manifest["opencv_built_in"]
                  + [manifest["opencv_modules"]] + manifest["opencv_modules"]["modules"]
                  + list(manifest["conda_from_source"].values()) + list(manifest["conda_embedded"].values())):
        assert entry["why"]


def test_python_gains_the_notices_for_code_compiled_into_it(supplements):
    files = supplements.python_supplements("3.12.15")
    assert [Path(file).name for file in files] == [
        "python-3.12.15-incorporated-software-licenses.rst", "python-3.12.15-HACL-LICENSE.txt"]
    incorporated = (REFERENCE / files[0]).read_text(encoding="utf-8")
    for part in ("Mersenne Twister", "SipHash24", "strtod and dtoa", "cfuhash", "Select kqueue"):
        assert part in incorporated
    assert "HACL* Contributors" in (REFERENCE / files[1]).read_text(encoding="utf-8")
    with pytest.raises(RuntimeError, match="Python 3.12.16 needs its extra licence texts checked"):
        supplements.python_supplements("3.12.16")


def test_numpy_gains_the_three_texts_its_licence_points_to(supplements):
    files = supplements.package_supplements("NumPy", "2.0.2", ["numpy/__init__.py"])
    assert [Path(file).name for file in files] == [
        "numpy-2.0.2-dragon4-LICENSE.txt", "numpy-2.0.2-lapack_lite-LICENSE.txt", "numpy-2.0.2-libdivide-LICENSE.txt"]
    assert "Copyright (c) 2014 Ryan Juckett" in (REFERENCE / files[0]).read_text(encoding="utf-8")


def test_a_new_version_of_a_supplemented_package_must_be_checked(supplements):
    with pytest.raises(RuntimeError, match="numpy 2.1.0 needs its extra licence texts checked"):
        supplements.package_supplements("numpy", "2.1.0", [])


def test_zlib_ng_notice_follows_the_library_not_the_package_name(supplements):
    bundled = ["PIL/.dylibs/libz.1.3.1.zlib-ng.dylib", "PIL/Image.py"]
    assert supplements.package_supplements("pillow", "12.3.0", bundled) == ["notices/macos/zlib-ng-2.3.3-LICENSE.md"]
    # A Conda Pillow links Conda's own zlib and needs nothing added, whatever its version.
    assert supplements.package_supplements("pillow", "12.9.0", ["PIL/Image.py"]) == []
    with pytest.raises(RuntimeError, match="pillow 12.9.0"):
        supplements.package_supplements("pillow", "12.9.0", bundled)


def test_built_in_lines_are_the_ones_that_name_compiled_in_code(supplements):
    assert supplements.built_in_lines(MAC_BUILD) == [
        "3rdparty dependencies: tegra_hal kleidicv_hal kleidicv kleidicv_thread",
        "Trace: YES (built-in)",
        "Built-in Unicode font: YES",
        "Custom HAL: YES (carotene (ver 0.0.1) KleidiCV (ver 26.03))",
        "Flatbuffers: builtin/3rdparty (25.9.23)",
    ]
    assert supplements.built_in_lines("    ZLib:   build (ver 1.3.1)\n    JPEG:   build-libjpeg-turbo (ver 3.1.2-80)\n") == [
        "ZLib: build (ver 1.3.1)", "JPEG: build-libjpeg-turbo (ver 3.1.2-80)"]


def test_mac_opencv_gains_carotene_and_kleidicv(supplements):
    names = [Path(file).name for file in supplements.opencv_supplements(MAC_BUILD)]
    assert names == ["opencv-5.0.0-carotene-LICENSE.txt", "kleidicv-26.03-NOTICE.txt", "kleidicv-26.03-Apache-2.0.txt",
                     "opencv-5.0.0-WenQuanYiMicroHei-NOTICE.txt", "opencv-5.0.0-SoftFloat-COPYING.txt",
                     "opencv-5.0.0-Rubik_OFL.txt", "opencv-5.0.0-dlpack-LICENSE.txt"]
    assert "SIL OPEN FONT LICENSE" in (REFERENCE / "notices/opencv-5.0.0-Rubik_OFL.txt").read_text(encoding="utf-8")
    carotene = (REFERENCE / "notices/macos/opencv-5.0.0-carotene-LICENSE.txt").read_text(encoding="utf-8")
    assert "NVIDIA Corporation" in carotene and "Copyright (c) 2006, 2008 Edward Rosten" in carotene
    assert "Arm Limited" in (REFERENCE / "notices/macos/kleidicv-26.03-NOTICE.txt").read_text(encoding="utf-8")


def test_conda_opencv_gains_the_parts_compiled_into_it(supplements):
    names = {Path(file).name for file in supplements.opencv_supplements(WINDOWS_BUILD)}
    assert names == {"ippicv-2026.0.0-EULA.txt", "ippicv-2026.0.0-third-party-programs.txt",
                     "opencv-5.0.0-ittnotify-BSD-3-Clause.txt", "opencv-5.0.0-clapack-LICENSE.txt",
                     "COPYING.README", "COPYING.MPL2", "COPYING.BSD", "COPYING.APACHE", "COPYING.MINPACK",
                     "opencv-5.0.0-WenQuanYiMicroHei-NOTICE.txt"} | MODULE_NOTICES
    assert "Intel Simplified Software License" in (REFERENCE / "notices/conda/ippicv-2026.0.0-EULA.txt").read_text(encoding="utf-8")


def test_linux_opencv_gains_the_mlas_kernels_that_windows_does_not_build(supplements):
    linux = WINDOWS_BUILD.replace("Lapack:                      YES (Built-In libclapack)", "Lapack:                      YES (Unknown lapack cblas)") \
        + "    DNN MLAS:                    YES (SGEMM-only, vendored)\n      ASM kernels:               YES (X86_64: SSE2, AVX)\n"
    assert "DNN MLAS: YES (SGEMM-only, vendored)" in supplements.built_in_lines(linux)
    names = {Path(file).name for file in supplements.opencv_supplements(linux)}
    assert "opencv-5.0.0-mlas-LICENSE.txt" in names
    assert "Copyright (c) Microsoft Corporation" in (REFERENCE / "notices/linux/opencv-5.0.0-mlas-LICENSE.txt").read_text(encoding="utf-8")
    # Windows reports why it was not built; that is still a "no".
    windows = WINDOWS_BUILD + "    DNN MLAS:                    NO (no ASM compiler available for AMD64)\n"
    assert not [line for line in supplements.built_in_lines(windows) if line.startswith("DNN MLAS")]
    assert "opencv-5.0.0-mlas-LICENSE.txt" not in {Path(file).name for file in supplements.opencv_supplements(windows)}
    with pytest.raises(RuntimeError, match="DNN MLAS: YES \\(full, vendored\\)"):
        supplements.opencv_supplements("    DNN MLAS:                    YES (full, vendored)\n")


def test_third_party_code_inside_a_module_goes_wherever_that_module_is_built(supplements):
    mac = {Path(file).name for file in supplements.opencv_supplements(MAC_BUILD)}
    # Every build has the core, drawing and Python modules; macOS leaves the others out and has no Qt window.
    assert MODULE_NOTICES & mac == {"opencv-5.0.0-SoftFloat-COPYING.txt", "opencv-5.0.0-Rubik_OFL.txt",
                                    "opencv-5.0.0-dlpack-LICENSE.txt"}
    assert MODULE_NOTICES <= {Path(file).name for file in supplements.opencv_supplements(WINDOWS_BUILD)}
    without_window = WINDOWS_BUILD.replace("GUI:                           QT6", "GUI:                           NONE")
    assert "opencv-5.0.0-highgui-Material-Readme.txt" not in {
        Path(file).name for file in supplements.opencv_supplements(without_window)}
    reference = REFERENCE / "notices"
    assert "Berkeley SoftFloat Release 3c" in (reference / "opencv-5.0.0-SoftFloat-COPYING.txt").read_text(encoding="utf-8")
    assert "Per-Erik Forssen" in (reference / "conda/opencv-5.0.0-mscr-chi_table_LICENSE.txt").read_text(encoding="utf-8")
    assert "Spotify AB" in (reference / "conda/opencv-5.0.0-annoy-LICENSE.txt").read_text(encoding="utf-8")
    nanoflann = (reference / "conda/opencv_contrib-5.0.0-alphamat-nanoflann-LICENSE.txt").read_text(encoding="utf-8")
    assert "Copyright 2011-2025  Jose Luis Blanco" in nanoflann and nanoflann.count("Redistributions in binary form") == 2
    font = (reference / "opencv-5.0.0-WenQuanYiMicroHei-NOTICE.txt").read_text(encoding="utf-8")
    assert "WenQuanYi Board of Trustees" in font and "Google Corporation" in font and "Apache License, Version 2.0" in font


def test_an_opencv_whose_modules_were_not_checked_stops_the_build(supplements):
    assert supplements.opencv_version(MAC_BUILD) == "5.0.0"
    assert supplements.built_modules(MAC_BUILD) == "core flann geometry highgui imgcodecs imgproc python3 videoio".split()
    with pytest.raises(RuntimeError, match="does not state its version and the modules it built"):
        supplements.opencv_supplements("    Eigen:                       NO\n")
    with pytest.raises(RuntimeError, match="OpenCV 5.1.0 needs the licences of the third-party code inside its modules checked"):
        supplements.opencv_supplements(MAC_BUILD.replace("OpenCV 5.0.0", "OpenCV 5.1.0"))
    with pytest.raises(RuntimeError, match="not been checked for third-party licence files: sfm, viz"):
        supplements.opencv_supplements(MAC_BUILD.replace("python3 videoio", "python3 sfm videoio viz"))
    manifest = supplements.load()["opencv_modules"]
    named = [entry["module"] for entry in manifest["modules"]]
    assert not set(named) & set(manifest["no_separate_notice"])
    assert set(CONDA_MODULES.split()) | {"bioinspired"} <= set(named) | set(manifest["no_separate_notice"])


def test_licence_files_that_condas_opencv_installs_are_all_accounted_for(supplements):
    linux = WINDOWS_BUILD.replace("Lapack:                      YES (Built-In libclapack)", "Lapack:                      YES (Unknown lapack cblas)")
    assert supplements.opencv_installed_gaps(linux, LINUX_INSTALLED) == []
    assert supplements.opencv_installed_gaps(WINDOWS_BUILD, WINDOWS_INSTALLED) == []
    assert supplements.opencv_installed_gaps(MAC_BUILD, []) == []
    # A part that neither the build summary nor the module list revealed.
    assert supplements.opencv_installed_gaps(linux, LINUX_INSTALLED + ["quirc-LICENSE"]) == ["quirc-LICENSE"]
    # An installed text whose entry did not apply to this build is a gap too.
    assert supplements.opencv_installed_gaps(linux, WINDOWS_INSTALLED) == ["clapack-lapack_LICENSE"]
    assert supplements.opencv_installed_gaps(MAC_BUILD, ["mscr-chi_table_LICENSE.txt"]) == ["mscr-chi_table_LICENSE.txt"]


@pytest.mark.parametrize("line", [
    "    Custom HAL:                  YES (carotene (ver 0.0.1) KleidiCV (ver 27.01))",
    "    Eigen:                       YES (ver 5.1.0)",
    "    Protobuf:                    build (3.19.1)",
    "    3rdparty dependencies:       libprotobuf ade ittnotify",
])
def test_an_unrecorded_built_in_part_stops_the_build(supplements, line):
    with pytest.raises(RuntimeError, match="built-in part with no recorded licence text"):
        supplements.opencv_supplements(line + "\n")


def test_supplements_are_filed_without_their_platform_folder(supplements):
    assert supplements.destination("notices/conda/eigen-5.0.1/COPYING.MPL2") == Path("eigen-5.0.1/COPYING.MPL2")
    assert supplements.destination("notices/macos/Mantle-LICENSE.md") == Path("Mantle-LICENSE.md")
    assert supplements.destination("notices/linux/opencv-5.0.0-mlas-LICENSE.txt") == Path("opencv-5.0.0-mlas-LICENSE.txt")
    assert supplements.destination("notices/numpy-2.0.2-dragon4-LICENSE.txt") == Path("numpy-2.0.2-dragon4-LICENSE.txt")
    assert supplements.destination("licenses/Apache-2.0.txt") == Path("Apache-2.0.txt")


def test_crate_list_gaps_and_copyleft_only_crates_are_found(supplements):
    listed = supplements.crates(CRATE_LIST)
    assert [(crate["name"], crate["version"]) for crate in listed] == [
        ("complete", "1.0.0"), ("gap", "0.2.0"), ("weak-copyleft", "3.1.0"), ("choice", "5.2.0")]
    assert [(crate["name"], crate["missing"]) for crate in supplements.crate_gaps(CRATE_LIST)] == [
        ("gap", ["MIT", "Apache-2.0"])]
    assert [crate["name"] for crate in listed if supplements.copyleft_only(crate["license"])] == ["weak-copyleft"]
    assert not supplements.copyleft_only("(Apache-2.0 OR MIT) AND BSD-3-Clause")
    assert supplements.copyleft_only("MPL-2.0 AND MIT")


def test_a_crate_gap_needs_a_recorded_text_for_that_exact_version(supplements, tmp_path):
    with pytest.raises(RuntimeError, match=r"lists Rust crates without their licence text: gap 0.2.0.*recover_conda_crate_licenses"):
        supplements.crate_supplement("example", "1.0", CRATE_LIST, tmp_path)
    recorded = tmp_path / "example-1.0-crate-licenses.txt"
    recorded.write_text("=== gap 0.1.9 ===\nMIT: an older version\n")
    with pytest.raises(RuntimeError, match="gap 0.2.0"):
        supplements.crate_supplement("example", "1.0", CRATE_LIST, tmp_path)
    recorded.write_text("=== gap 0.2.0 ===\nMIT: recovered\n")
    assert supplements.crate_supplement("example", "1.0", CRATE_LIST, tmp_path) == recorded
    assert supplements.crate_supplement("example", "1.0", CRATE_LIST.replace("NOT FOUND", "|\n      text"), tmp_path) is None


def test_recorded_crate_texts_point_only_to_reference_texts_that_exist():
    for file in sorted((REFERENCE / "notices/conda").glob("*-crate-licenses.txt")):
        text = file.read_text(encoding="utf-8")
        assert "NOT FOUND" in text.split("===")[0]  # the header says what the file is for
        mentions = re.findall(r"\breference/([\w./-]+\.txt)", text)
        assert mentions
        for mention in mentions:
            assert (REFERENCE / mention).is_file(), mention


def crate_archive(path, name, version, files):
    with tarfile.open(path, "w:gz") as archive:
        for member, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{name}-{version}/{member}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def test_recovery_prefers_the_crates_own_text_and_names_authors_otherwise(tmp_path, monkeypatch):
    recovery = load_script("recover_conda_crate_licenses")
    crate_archive(tmp_path / "gap-0.2.0.crate", "gap", "0.2.0", {
        "Cargo.toml": '[package]\nname = "gap"\nversion = "0.2.0"\nauthors = ["A. Author"]\nlicense = "MIT OR Apache-2.0"\n',
        "LICENSE-MIT": "Copyright (c) 2020 A. Author\n\nPermission is hereby granted, free of charge, to any person\n",
        "src/LICENSE": "nested files are not the crate's licence",
    })
    checksum = hashlib.sha256((tmp_path / "gap-0.2.0.crate").read_bytes()).hexdigest()
    (tmp_path / "gap.index").write_text(json.dumps({"name": "gap", "vers": "0.2.0", "cksum": checksum}) + "\n")
    monkeypatch.setattr(recovery, "download", lambda url: pytest.fail(f"unexpected download: {url}"))
    text = recovery.recover("example", "1.0", CRATE_LIST, tmp_path)
    assert "=== gap 0.2.0 ===" in text
    assert "Authors named in Cargo.toml: A. Author" in text
    assert "MIT: LICENSE-MIT from the crate:" in text and "Copyright (c) 2020 A. Author" in text
    assert "Apache-2.0: the crate ships no file with this text. The standard text is reference/licenses/Apache-2.0.txt." in text
    assert "nested files" not in text


def test_recovery_refuses_a_crate_that_differs_from_the_registry(tmp_path, monkeypatch):
    recovery = load_script("recover_conda_crate_licenses")
    crate_archive(tmp_path / "gap-0.2.0.crate", "gap", "0.2.0", {"Cargo.toml": "[package]\n"})
    (tmp_path / "gap.index").write_text(json.dumps({"name": "gap", "vers": "0.2.0", "cksum": "0" * 64}) + "\n")
    with pytest.raises(ValueError, match="does not match the crates.io checksum"):
        recovery.recover("example", "1.0", CRATE_LIST, tmp_path)
    assert not (tmp_path / "gap-0.2.0.crate").exists()


def test_release_sources_are_pinned_and_come_over_https(sources):
    manifest = sources.load()
    assert manifest["sources"]
    for entry in manifest["sources"]:
        assert ("sha256" in entry) != ("content_sha256" in entry), entry["name"]
        assert re.fullmatch(r"[0-9a-f]{64}", entry.get("sha256") or entry["content_sha256"])
        assert entry["url"].startswith("https://") and Path(entry["filename"]).name == entry["filename"]
        assert set(entry["platforms"]) <= {"mac", "win", "linux"} and entry["platforms"]
        assert entry["why"] and entry["license"]
    by_platform = {platform: {entry["name"] for entry in manifest["sources"] if platform in entry["platforms"]}
                   for platform in ("mac", "win", "linux")}
    for names in by_platform.values():
        assert {"Electron", "Chromium FFmpeg", "symphonia-core"} <= names
    assert "KleidiCV" in by_platform["mac"] and "KleidiCV" not in by_platform["win"]
    assert {"Eigen", "cssparser", "selectors"} <= by_platform["win"]
    # Linux bundles OpenCV's Eigen but not librsvg, so it carries none of librsvg's crates.
    assert "Eigen" in by_platform["linux"] and by_platform["win"] - by_platform["linux"] == {
        "cssparser", "cssparser-color", "cssparser-macros", "dtoa-short", "selectors"}
    assert "Eigen" not in by_platform["mac"]


def test_electron_sources_are_those_of_the_electron_in_the_lockfile(sources):
    manifest = sources.load()
    lock = json.loads((ROOT / "desktop/package-lock.json").read_text(encoding="utf-8"))
    version = lock["packages"]["node_modules/electron"]["version"]
    assert manifest["electron"]["version"] == version
    electron = [entry for entry in manifest["sources"] if entry["name"] == "Electron"]
    assert [entry["url"] for entry in electron] == [f"https://github.com/electron/electron/archive/refs/tags/v{version}.tar.gz"]
    ffmpeg, = [entry for entry in manifest["sources"] if entry["name"] == "Chromium FFmpeg"]
    assert manifest["electron"]["ffmpeg_revision"] in ffmpeg["url"]
    for entry in manifest["sources"]:
        if entry["name"].startswith("symphonia"):
            assert f"/refs/tags/{manifest['electron']['chromium']}/" in entry["url"]


def test_packaging_stops_when_a_different_electron_is_installed(sources, tmp_path):
    installed = tmp_path / "desktop/node_modules/electron"
    installed.mkdir(parents=True)
    (installed / "package.json").write_text(json.dumps({"version": "45.0.0"}))
    with pytest.raises(ValueError, match=r"holds Electron 45.0.0.*pins the sources of Electron 44"):
        list(sources.release_sources("mac", tmp_path / "cache", tmp_path))


def plain_tar(path, files, mtime, compresslevel):
    with tarfile.open(path, "w:gz", compresslevel=compresslevel) as archive:
        for name, text in files:
            info = tarfile.TarInfo(name)
            info.size = len(text)
            info.mtime = mtime
            archive.addfile(info, io.BytesIO(text))


def test_a_generated_archive_is_pinned_by_its_contents_not_its_bytes(sources, tmp_path):
    files = [("a/one.c", b"int one;\n"), ("a/two.c", b"int two;\n")]
    plain_tar(tmp_path / "first.tar.gz", files, 1, 9)
    plain_tar(tmp_path / "second.tar.gz", list(reversed(files)), 2_000_000_000, 1)
    plain_tar(tmp_path / "changed.tar.gz", [("a/one.c", b"int one;\n"), ("a/two.c", b"int 2;\n")], 1, 9)
    assert sources.file_digest(tmp_path / "first.tar.gz") != sources.file_digest(tmp_path / "second.tar.gz")
    assert sources.content_digest(tmp_path / "first.tar.gz") == sources.content_digest(tmp_path / "second.tar.gz")
    assert sources.content_digest(tmp_path / "first.tar.gz") != sources.content_digest(tmp_path / "changed.tar.gz")


def test_a_source_is_taken_from_the_native_build_only_when_it_matches(sources, tmp_path, monkeypatch):
    built = tmp_path / "build/work/part.tar.gz"
    built.parent.mkdir(parents=True)
    plain_tar(built, [("part/a.c", b"int a;\n")], 1, 9)
    entry = {"name": "part", "filename": "part.tar.gz", "url": "https://example.invalid/part.tar.gz",
             "build_cache": "build/work/part.tar.gz", "content_sha256": sources.content_digest(built)}
    monkeypatch.setattr(sources, "urlopen", lambda *_args, **_kwargs: pytest.fail("downloaded a source that was at hand"))
    target = sources.fetch(entry, tmp_path / "cache", tmp_path)
    assert target.read_bytes() == built.read_bytes()

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    monkeypatch.setattr(sources, "urlopen", lambda *_args, **_kwargs: Response(b"not the pinned archive"))
    with pytest.raises((ValueError, tarfile.TarError)):
        sources.fetch(dict(entry, filename="other.tar.gz", build_cache="build/work/absent.tar.gz"), tmp_path / "cache", tmp_path)
    assert not (tmp_path / "cache/other.tar.gz").exists() and not (tmp_path / "cache/other.tar.gz.part").exists()
    with pytest.raises(ValueError, match="Invalid release source entry"):
        sources.fetch(dict(entry, url="http://example.invalid/part.tar.gz"), tmp_path / "cache", tmp_path)


def test_a_copyleft_only_crate_needs_its_source_listed(sources, tmp_path):
    folder = tmp_path / "native/example-1.0"
    folder.mkdir(parents=True)
    (folder / "1-THIRDPARTY.yml").write_text(CRATE_LIST)
    with pytest.raises(ValueError, match=r"weak-copyleft 3.1.0 \(MPL-2.0, in example-1.0\)"):
        sources.check_crate_sources({"sources": []}, tmp_path, "win")
    listed = {"sources": [{"crate": "weak-copyleft", "version": "3.1.0", "platforms": ["win"]}]}
    sources.check_crate_sources(listed, tmp_path, "win")
    # A source carried only by another platform's archive does not cover this one.
    with pytest.raises(ValueError, match="for linux: weak-copyleft 3.1.0"):
        sources.check_crate_sources(listed, tmp_path, "linux")


def test_qt_gains_the_notices_for_the_code_inside_it(supplements):
    recorded = REFERENCE / "notices/conda/qt-6.12.1-third-party-licenses.txt"
    for binary in ("Qt6Core.dll", "qt6/plugins/platforms/qwindows.dll", "libQt6XcbQpa.so.6",
                   "qt6\\plugins\\platforms\\qoffscreen.dll", "libqxcb.so", "libQt6WaylandClient.so.6"):
        assert supplements.embedded_supplement("qt6-main", "6.12.1", binary) == recorded
    assert supplements.embedded_supplement("libzlib", "1.3.2", "zlib.dll") is None
    text = recorded.read_text(encoding="utf-8")
    assert "=== Easing Equations by Robert Penner (easing) ===" in text and "=== MD4C (md4c) ===" in text
    assert "=== Standard text: Unicode-3.0 ===" in text
    assert "holds no text" not in text and "none stated" not in text


def test_a_part_of_qt_outside_qt_base_stops_the_build(supplements):
    with pytest.raises(RuntimeError, match="Qt6Svg.dll belongs to qt6-main but is not among the libraries"):
        supplements.embedded_supplement("qt6-main", "6.12.1", "Qt6Svg.dll")
    with pytest.raises(RuntimeError, match="is not among the libraries that qt-6.12.1-third-party-licenses.txt covers"):
        supplements.embedded_supplement("qt6-main", "6.12.1", "qt6/plugins/imageformats/qsvg.dll")


def test_a_new_qt_needs_its_notices_recovered_again(supplements):
    with pytest.raises(RuntimeError, match="run scripts/recover_conda_qt_notices.py on the retained source"):
        supplements.embedded_supplement("qt6-main", "6.13.0", "Qt6Core.dll")


def test_libuuid_gains_its_copyright_notices(supplements):
    recorded = REFERENCE / "notices/conda/libuuid-2.42.4-copyright-lines.txt"
    assert supplements.embedded_supplement("libuuid", "2.42.4", "libuuid.so.1") == recorded
    text = recorded.read_text(encoding="utf-8")
    assert "Copyright (C) 1996, 1997, 1998, 1999 Theodore Ts'o.\n  gen_uuid.c\n" in text
    assert "  libuuid.sym\n" in text  # the symbol-version script is a build input too
    assert supplements.qt_covered(text) == {"uuid"}
    with pytest.raises(RuntimeError, match="run scripts/recover_conda_copyright_lines.py on the retained source"):
        supplements.embedded_supplement("libuuid", "2.43.0", "libuuid.so.1")
    # Its Conda package ships util-linux's GPL text; the collector takes libuuid's own from the source.
    select = supplements.from_source("libuuid")["select"]
    names = ["notice-util-linux-2.42.4_COPYING", "notice-util-linux-2.42.4_libuuid_COPYING",
             "notice-util-linux-2.42.4_libmount_COPYING", "notice-util-linux-2.42.4_Documentation_licenses_COPYING.BSD-3-Clause",
             "notice-util-linux-2.42.4_Documentation_licenses_COPYING.GPL-2.0-or-later"]
    assert [name for name in names if re.search(select, name)] == [names[1], names[3]]


def test_copyright_notices_come_from_the_named_folder_of_the_source(tmp_path):
    recovery = load_script("recover_conda_copyright_lines")
    terms = " * 2. Redistributions in binary form must reproduce the above copyright\n *    notice\n */\n"
    files = {
        "libexample/src/make.c": "/*\n * make.c\n *\n * Copyright (C) 1996, 1997 A. Author.\n *\n" + terms,
        "libexample/src/part/more.h": "/* Copyright (C) 1996, 1997   A. Author. */\n// Copyright 2017 B. Writer\n",
        "libexample/src/notes.txt": "Copyright (C) 2001 Not Source\n",
        "libother/src/else.c": "/* Copyright (C) 2005 Someone Else */\n",
    }
    with tarfile.open(tmp_path / "source.tar.gz", "w:gz") as archive:
        for member, text in files.items():
            info = tarfile.TarInfo(f"example-1.0/{member}")
            info.size = len(text.encode())
            archive.addfile(info, io.BytesIO(text.encode()))
    assert recovery.copyright_notices(tmp_path / "source.tar.gz", "libexample/src") == {
        "Copyright (C) 1996, 1997 A. Author.": ["make.c", "part/more.h"], "Copyright 2017 B. Writer": ["part/more.h"]}
    text = recovery.recover("libexample", "1.0", tmp_path / "source.tar.gz", "/libexample/src/", ["example"],
                            "https://example.org/source.tar.gz")
    assert text.startswith("Copyright notices in the source files of libexample 1.0\n")
    assert "https://example.org/source.tar.gz\nSHA-256 " + hashlib.sha256((tmp_path / "source.tar.gz").read_bytes()).hexdigest() in text
    assert "\nLibraries covered: example\n" in text and "Someone Else" not in text and "Not Source" not in text
    with pytest.raises(ValueError, match="No copyright notices found under libmissing"):
        recovery.copyright_notices(tmp_path / "source.tar.gz", "libmissing")


def test_sources_of_a_package_no_longer_bundled_are_dropped(tmp_path):
    retain = load_script("prepare_conda_sources")
    prefix, output = tmp_path / "native-conda", tmp_path / "conda-sources"
    (prefix / "conda-meta").mkdir(parents=True)
    for name in ("kept", "unbundled"):
        (prefix / "conda-meta" / f"{name}-1.0-h0_0.json").write_text(json.dumps({"name": name}))
        (output / f"{name}-1.0-h0_0").mkdir(parents=True)
        (output / f"{name}-1.0-h0_0/conda-record.json").write_text("{}")
        (output / f"{name}-1.0.tar.gz").write_bytes(b"source")
    (output / "shared-1.0.tar.gz").write_bytes(b"source")
    (output / "left-over.tar.gz.part").write_bytes(b"partial")
    evidence = {f"{name}-1.0-h0_0.json": {"sources": [{"path": f"conda-sources/{name}-1.0.tar.gz"},
                                                       {"path": "conda-sources\\shared-1.0.tar.gz"}], "notices": []}
                for name in ("kept", "unbundled", "removed")}
    assert retain.drop_unneeded(evidence, {"kept"}, prefix, output) == ["removed-1.0-h0_0", "unbundled-1.0-h0_0"]
    assert list(evidence) == ["kept-1.0-h0_0.json"]
    assert sorted(item.name for item in output.iterdir()) == ["kept-1.0-h0_0", "kept-1.0.tar.gz", "shared-1.0.tar.gz"]


@pytest.mark.parametrize("member", [
    "gcc-16.2.0/COPYING3.LIB", "gcc-16.2.0/COPYING.RUNTIME", "x/COPYINGv2", "x/LICENSE", "x/LICENSE-MIT", "x/License.txt",
    "x/LICENCE.md", "x/LICENSES.txt", "x/LICENSE_1_0.txt", "x/license2.txt", "freetype/docs/FTL.TXT",
    "qt/qtbase/LICENSES/LicenseRef-Qt-Commercial.txt", "qt/qtbase/src/3rdparty/assimp/LICENSE_irrxml.txt",
])
def test_licence_texts_are_picked_out_of_a_source_archive(member):
    assert load_script("prepare_conda_sources").is_notice(member)


def test_a_source_folder_named_like_a_test_folder_still_gives_its_licence():
    assert load_script("prepare_conda_sources").is_notice("tests/COPYING")


def test_dbus_takes_every_licence_text_its_notice_points_to(supplements):
    select = supplements.from_source("dbus")["select"]
    names = ["notice-dbus-1.16.2_COPYING", "notice-dbus-1.16.2_LICENSES_MIT.txt", "notice-dbus-1.16.2_LICENSES_AFL-2.1.txt",
             "notice-dbus-1.16.2_LICENSES_LicenseRef-CMakeScripts.txt"]
    assert all(re.search(select, name) for name in names)
    assert not re.search(select, "notice-dbus-1.16.2_cmake_modules_COPYING-CMAKE-SCRIPTS")


@pytest.mark.parametrize("member", [
    "qt/qtbase/src/widgets/doc/images/licensewizard-flow.png", "qt/qtbase/examples/widgets/dialogs/licensewizard/licensewizard.cpp",
    "qt/qt3d/licenseRule.json", "qt/qtbase/src/tools/moc/util/licenseheader.cpp.in", "x/copyinglist.c", "x/README",
    "qt/qtdeclarative/tests/auto/qml/ecmascripttests/test262/tools/lint/lib/checks/license.py",
    "qt/qtdeclarative/tests/auto/qml/ecmascripttests/test262/tools/lint/test/fixtures/license_missing.js",
    "qt/qtbase/LICENSES/picture.png", "qt/qtbase/tests/auto/cmake/RunCMake/Sbom/licenses.cmake",
    "qt/qtdeclarative/tests/auto/qml/ecmascripttests/test262/tools/lint/test/fixtures/license_alternate_4,js",
    "qt/qt3d/examples/qt3d/exampleresources/assets/LICENSE", "ffmpeg-9.0.2/tests/checkasm/ext/LICENSE",
])
def test_files_that_only_begin_like_a_licence_name_are_left_in_the_archive(member):
    assert not load_script("prepare_conda_sources").is_notice(member)


def qt_archive(path, files):
    with tarfile.open(path, "w:gz") as archive:
        for member, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"qt-everywhere-src-9.9.0/{member}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


QT_SOURCE = {
    "qtbase/LICENSES/CC0-1.0.txt": "Creative Commons Legal Code\nCC0 1.0 Universal\n",
    "qtbase/LICENSES/MIT.txt": "MIT License\n",
    "qtbase/src/corelib/CMakeLists.txt": "qt_internal_add_module(Core\n    QMAKE_MODULE_CONFIG moc\n)\n",
    "qtbase/src/plugins/platforms/xcb/CMakeLists.txt":
        "qt_internal_add_module(XcbQpaPrivate\n    CONFIG_MODULE_NAME xcb_qpa_lib\n)\n"
        "qt_internal_add_plugin(QXcbIntegrationPlugin\n    OUTPUT_NAME qxcb\n    PLUGIN_TYPE platforms\n)\n",
    # Qt's records hold raw line breaks inside strings.
    "qtbase/src/3rdparty/easing/qt_attribution.json": json.dumps({
        "Id": "easing", "Name": "Easing Equations", "QDocModule": "qtcore", "QtUsage": "Used in Qt Core\n (QEasingCurve).",
        "License": "BSD 3-clause", "LicenseId": "BSD-3-Clause", "LicenseFile": "LICENSE",
        "Copyright": ["Copyright (c) 2001 Robert Penner"]}).replace("\\n", "\n"),
    "qtbase/src/3rdparty/easing/LICENSE": "Redistribution and use in source and binary forms\n",
    "qtbase/src/corelib/tools/qt_attribution.json": json.dumps([
        {"Id": "md4", "Name": "MD4", "QDocModule": "qtcore", "License": "Public Domain", "LicenseId": "CC0-1.0",
         "Copyright": "Written by Alexander Peslyak"},
        {"Id": "android-native-style", "Name": "Native Style for Android", "License": "Apache License 2.0",
         "LicenseId": "Apache-2.0", "LicenseFile": "ANDROID-LICENSE"}]),
    "qtbase/src/corelib/tools/ANDROID-LICENSE": "Apache License\n",
    "qtsvg/src/3rdparty/qt_attribution.json": json.dumps({"Id": "elsewhere", "Name": "Not in Qt Base"}),
}


def test_qt_notices_come_from_the_records_in_qt_bases_source(supplements, tmp_path):
    recovery = load_script("recover_conda_qt_notices")
    qt_archive(tmp_path / "qt.tar.gz", QT_SOURCE)
    text = recovery.recover("9.9.0", tmp_path / "qt.tar.gz", "https://example.org/qt.tar.gz")
    assert text.startswith("Third-party code inside Qt Base 9.9.0\n")
    assert "https://example.org/qt.tar.gz\nSHA-256 " + hashlib.sha256((tmp_path / "qt.tar.gz").read_bytes()).hexdigest() in text
    assert "=== Easing Equations (easing) ===\nIn Qt's source: qtbase/src/3rdparty/easing\nUsed by: qtcore. Used in Qt Core (QEasingCurve)." in text
    assert "  Copyright (c) 2001 Robert Penner\nLicence text, qtbase/src/3rdparty/easing/LICENSE:\n\nRedistribution and use" in text
    assert "=== MD4 (md4) ===" in text and "Licence text: the standard text CC0-1.0, at the end of this file." in text
    assert "=== Standard text: CC0-1.0 ===\n\nCreative Commons Legal Code" in text
    assert "=== Standard text: MIT ===" not in text  # only the texts an entry names
    assert "Native Style for Android (Android)" in text and "=== Native Style for Android" not in text
    assert "Not in Qt Base" not in text
    assert supplements.qt_covered(text) == {"Qt6Core", "Qt6XcbQpa", "qxcb"}


def test_qt_recovery_stops_when_a_named_licence_file_is_absent(tmp_path):
    recovery = load_script("recover_conda_qt_notices")
    files = {name: text for name, text in QT_SOURCE.items() if not name.endswith("easing/LICENSE")}
    qt_archive(tmp_path / "qt.tar.gz", files)
    with pytest.raises(ValueError, match="name files that the archive lacks: src/3rdparty/easing/LICENSE"):
        recovery.recover("9.9.0", tmp_path / "qt.tar.gz", "https://example.org/qt.tar.gz")


def collector_with(monkeypatch, owners):
    collector = load_script("collect_licenses")
    monkeypatch.setattr(collector, "_conda_owners", lambda: owners)
    monkeypatch.setattr(collector, "_debian_owner", lambda _source: (None, []))
    monkeypatch.setattr(collector, "_homebrew_owner", lambda _source: (None, [], []))
    return collector


def native_input(tmp_path, name="vendor.dll"):
    binary = tmp_path / name
    binary.write_bytes(b"native input")
    toc = tmp_path / "COLLECT-00.toc"
    toc.write_text(repr(([(name, str(binary), "BINARY")],)))
    return binary, toc


def test_a_notice_that_only_points_elsewhere_leaves_the_library_open(tmp_path, monkeypatch):
    binary, toc = native_input(tmp_path)
    pointer = tmp_path / "COPYING"
    pointer.write_text("PCRE2 LICENCE\n\nPlease see the file LICENCE.md in the PCRE2 distribution.\n")
    owner = {"name": "pcre2", "version": "10.49", "license": "BSD-3-Clause"}
    collector = collector_with(monkeypatch, {str(binary.resolve()): (owner, [pointer])})
    output = tmp_path / "out"
    output.mkdir()
    assert collector.collect_native_notices(output, toc, []) == ["vendor.dll"]
    record, = json.loads((output / "native-inventory.json").read_text(encoding="utf-8"))["binaries"]
    assert record["notice_coverage"] == "needs-review" and "points to a licence text" in record["notice_review"]


def test_a_rust_library_ships_its_recovered_crate_texts_beside_its_list(tmp_path, monkeypatch):
    binary, toc = native_input(tmp_path)
    listing = tmp_path / "THIRDPARTY.yml"
    listing.write_text(CRATE_LIST)
    licence = tmp_path / "LICENSE"
    licence.write_text("x" * 600)
    owner = {"name": "example", "version": "1.0", "license": "BSD-2-Clause"}
    collector = collector_with(monkeypatch, {str(binary.resolve()): (owner, [licence, listing])})
    output = tmp_path / "out"
    output.mkdir()
    recorded = tmp_path / "recorded"
    recorded.mkdir()
    supplements = sys.modules["notice_supplements"]
    monkeypatch.setattr(collector, "crate_supplement",
                        lambda name, version, text: supplements.crate_supplement(name, version, text, recorded))
    with pytest.raises(RuntimeError, match="gap 0.2.0"):
        collector.collect_native_notices(output, toc, [])
    (recorded / "example-1.0-crate-licenses.txt").write_text("=== gap 0.2.0 ===\nMIT: recovered\n")
    assert collector.collect_native_notices(output, toc, []) == []
    record, = json.loads((output / "native-inventory.json").read_text(encoding="utf-8"))["binaries"]
    assert [Path(file).name for file in record["license_files"]] == [
        "0-LICENSE", "1-THIRDPARTY.yml", "2-example-1.0-crate-licenses.txt"]


def test_qt_ships_the_notices_for_the_code_inside_it_beside_its_licence(tmp_path, monkeypatch):
    binary, toc = native_input(tmp_path, "Qt6Core.dll")
    licence = tmp_path / "LGPL-3.0-only.txt"
    licence.write_text("GNU LESSER GENERAL PUBLIC LICENSE " * 30)
    owner = {"name": "qt6-main", "version": "6.12.1", "license": "LGPL-3.0-only"}
    collector = collector_with(monkeypatch, {str(binary.resolve()): (owner, [licence])})
    output = tmp_path / "out"
    output.mkdir()
    assert collector.collect_native_notices(output, toc, []) == []
    record, = json.loads((output / "native-inventory.json").read_text(encoding="utf-8"))["binaries"]
    assert [Path(file).name for file in record["license_files"]] == [
        "0-LGPL-3.0-only.txt", "1-qt-6.12.1-third-party-licenses.txt"]
    assert (output / record["license_files"][1]).stat().st_size > 100_000

    other, toc = native_input(tmp_path, "Qt6Svg.dll")
    collector = collector_with(monkeypatch, {str(other.resolve()): (owner, [licence])})
    with pytest.raises(RuntimeError, match="is not among the libraries that qt-6.12.1-third-party-licenses.txt covers"):
        collector.collect_native_notices(output, toc, [])


def test_package_supplements_are_filed_with_the_package_and_inventoried(tmp_path):
    collector = load_script("collect_licenses")
    licence = tmp_path / "site/numpy-2.0.2.dist-info/LICENSE.txt"
    licence.parent.mkdir(parents=True)
    licence.write_text("NumPy licence")
    dist = SimpleNamespace(metadata={"Name": "numpy"}, version="2.0.2",
                           files=[Path("numpy-2.0.2.dist-info/LICENSE.txt")],
                           read_text=lambda _name: "Metadata", locate_file=lambda item: tmp_path / "site" / item)
    output = tmp_path / "out"
    output.mkdir()
    result = collector.package_notices(dist, output)
    added = [file for file in result["license_files"] if "supplements" in Path(file).parts]
    assert [Path(file).name for file in added] == [
        "numpy-2.0.2-dragon4-LICENSE.txt", "numpy-2.0.2-lapack_lite-LICENSE.txt", "numpy-2.0.2-libdivide-LICENSE.txt"]
    for file in result["license_files"]:
        assert (output / file).is_file()


def test_opencv_built_in_notices_join_the_opencv_package(tmp_path):
    collector = load_script("collect_licenses")
    inventory = [{"name": "opencv-python", "version": "5.0.0.93", "license": "Apache-2.0", "license_files": ["x"]}]
    collector.add_opencv_supplements(tmp_path, inventory, MAC_BUILD, installed=[])
    added = inventory[0]["license_files"][1:]
    assert [Path(file).name for file in added] == [
        "opencv-5.0.0-carotene-LICENSE.txt", "kleidicv-26.03-NOTICE.txt", "kleidicv-26.03-Apache-2.0.txt",
        "opencv-5.0.0-WenQuanYiMicroHei-NOTICE.txt", "opencv-5.0.0-SoftFloat-COPYING.txt",
        "opencv-5.0.0-Rubik_OFL.txt", "opencv-5.0.0-dlpack-LICENSE.txt"]
    assert all((tmp_path / file).is_file() and Path(file).parts[:2] == ("opencv-python-5.0.0.93", "supplements")
               for file in added)
    with pytest.raises(RuntimeError, match="no single opencv-python package"):
        collector.add_opencv_supplements(tmp_path, [], MAC_BUILD, installed=[])
    with pytest.raises(RuntimeError, match="installs licence files that no recorded entry accounts for: quirc-LICENSE"):
        collector.add_opencv_supplements(tmp_path, inventory, MAC_BUILD, installed=["SoftFloat-COPYING.txt", "quirc-LICENSE"])


def test_condas_installed_opencv_licences_are_read_from_its_record(tmp_path):
    collector = load_script("collect_licenses")
    meta = tmp_path / "conda-meta"
    meta.mkdir()
    (meta / "libopencv-5.0.0-qt6_h469fc51_605.json").write_text(json.dumps({"name": "libopencv", "files": [
        "lib/libopencv_core.so.500", "share/licenses/opencv5/SoftFloat-COPYING.txt",
        "share/licenses/opencv5/xfeatures2d-LICENSE.KAZE", "Library/etc/licenses/clapack-lapack_LICENSE",
        "share/opencv5/haarcascades/haarcascade_license_plate_rus_16stages.xml", "Library/LICENSE"]}), encoding="utf-8")
    (meta / "libopencv-headers-1.json").write_text(json.dumps({"name": "libopencv-headers", "files": [
        "share/licenses/opencv5/other-LICENSE"]}), encoding="utf-8")
    assert collector.installed_opencv_licences(tmp_path) == [
        "SoftFloat-COPYING.txt", "xfeatures2d-LICENSE.KAZE", "clapack-lapack_LICENSE"]
    assert collector.installed_opencv_licences(tmp_path / "absent") == []


def test_each_platforms_reference_copy_leaves_out_the_others_texts(tmp_path):
    archives = sys.modules.get("release_archive") or load_script("release_archive")
    import shutil
    kept = {}
    for platform in ("mac", "win", "linux"):
        target = tmp_path / platform
        shutil.copytree(REFERENCE, target, ignore=archives.reference_filter(REFERENCE, platform))
        kept[platform] = {file.relative_to(target).as_posix() for file in target.rglob("*") if file.is_file()}
    assert "notices/macos/Mantle-LICENSE.md" in kept["mac"]
    assert not any("conda" in name or "windows" in name or "linux" in name for name in kept["mac"])
    assert "notices/conda/librsvg-2.62.4-crate-licenses.txt" in kept["win"] & kept["linux"]
    assert "licenses/conda/MIT.txt" in kept["win"] and "windows-runtime.yml" in kept["win"]
    assert not any("macos" in name or "linux" in name for name in kept["win"])
    assert not any("macos" in name or "windows" in name for name in kept["linux"])
    for names in kept.values():
        assert {"licenses/MPL-2.0.txt", "notices/pyserial-3.5-LICENSE.txt", "notice-supplements.json",
                "release-sources.json"} <= names
