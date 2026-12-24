# Third-party notices

OpenScope's own code is provided under the [MIT License](LICENSE). Each component
below retains its upstream copyright, license, warranty disclaimer, and any
exceptions. The project MIT license does not replace those terms.

## Direct components

Versions below are the current build inputs. The Python version is selected by
the builder; the exact interpreter and bundled native components are recorded
per build. Follow the full notices for the actual artifacts being redistributed.

| Component | Version | License / attribution |
| --- | --- | --- |
| [Electron](https://github.com/electron/electron) | 44.7.2 | MIT; Electron contributors and GitHub Inc. Chromium and other embedded components retain the notices in `LICENSES.chromium.html`. |
| [CPython](https://www.python.org/) | 3.12.15 | PSF-2.0 and historical component licenses; retain the Python distribution's full license and native-library notices. The notices for third-party code compiled into Python (Mersenne Twister, SipHash, dtoa, HACL* and others) are added from its source. |
| [NumPy](https://numpy.org/) | 2.0.2 | BSD-3-Clause for NumPy. On macOS the wheel's licence file carries the notices of the libraries the wheel bundles; on Windows and Linux NumPy is Conda's package, and the libraries it links to are separate Conda packages with their notices under `native/`. Its Dragon4 (MIT), lapack-lite (BSD-3-Clause) and libdivide (Zlib) texts are added from the NumPy source. |
| [opencv-python](https://github.com/opencv/opencv-python) / [OpenCV](https://opencv.org/) | 5.0.0.93 wheel on macOS; Conda's OpenCV 5.0.0 on Windows and Linux | MIT for the Python packaging project; Apache-2.0 for OpenCV. On macOS the terms of the wheel's native libraries are in its `LICENSE-3RD-PARTY.txt`. On Windows and Linux each native library is its own Conda package, with its notices in its own folder under `native/`. On every platform the texts for the parts compiled into OpenCV itself are in OpenCV's `supplements` folder; see "Components inside other components". |
| [Pillow](https://python-pillow.org/) | 12.3.0 | MIT-CMU for this pinned release. On macOS the wheel's licence file adds the notices of the image and codec libraries inside it; on Windows and Linux those libraries are separate Conda packages with their notices under `native/`. |
| [dpkt](https://github.com/kbandla/dpkt) | 1.9.8 | BSD-3-Clause; Dug Song and contributors. Preserve the complete upstream notice. |
| [libpcap](https://www.tcpdump.org/) | Native build dependent | BSD-3-Clause and retained component notices; the Regents of the University of California and contributors. Linux bundles the installed library; macOS uses its system library. |
| [pyserial](https://github.com/pyserial/pyserial) | 3.5 | BSD-3-Clause; copyright 2001–2020 Chris Liechti. The complete version-matched notice is retained in `third_party/notices/pyserial-3.5-LICENSE.txt` because the wheel omits it. |
| [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf) | 0.149.17 | LGPL-2.1-or-later. Copyright 2003 Paul Scott-Murphy, 2014 William McBrine, and contributors. |
| [PyInstaller](https://pyinstaller.org/) | 6.22.2 | GPL-2.0-or-later with its distribution/bootloader exception; some files are Apache-2.0. Preserve the complete upstream `COPYING.txt`, including the exception. |

The Mac app contains three frameworks that Electron ships beside its own:
Squirrel and Mantle (MIT, GitHub Inc.; Mantle includes BSD-licensed code from
Proton, Bitswift Inc.) and ReactiveObjC (MIT, GitHub Inc.). Squirrel's notice is
in `LICENSES.chromium.html`; the other two are in
`licenses/reference/notices/macos/`.

Electron's Windows distribution includes `d3dcompiler_47.dll`, Microsoft's
Direct3D HLSL compiler for redistribution, copyright Microsoft Corporation. The
Windows package carries it unmodified, as Electron ships it.

Electron-builder 26.16.1 is an MIT-licensed build tool. Build-only tools listed
in the installed-package inventory are not necessarily bundled in the app. Its
optional `elevate.exe` update helper is not packaged.
Scapy is no longer a dependency and must not be included in newly built installers.

## Embedded multimedia and native libraries

OpenCV wheels contain FFmpeg and other native libraries. Non-headless wheels
can also include Qt, developed by The Qt Company Ltd. and contributors.
FFmpeg is developed by the FFmpeg contributors. Those libraries' terms apply in addition to OpenCV's
Apache-2.0 license. FFmpeg's license depends on the exact enabled features;
the packaging check requires an inspected LGPL configuration without
`--enable-gpl` or `--enable-nonfree`. Corresponding
sources and build details are to be provided with each binary release as
specified in the licensing guide. Qt's LGPLv3 terms require the accompanying
GPLv3 text as well as the LGPLv3 text; both are retained in `third_party/licenses/`.

The prepared runtimes bundle the FFmpeg and window toolkit versions below.
Packaging compares each platform's row with the libraries frozen into that
build and stops if they differ.

| Package | FFmpeg | Window toolkit |
| --- | --- | --- |
| macOS | 8.1.3, LGPL 2.1 or later | Cocoa |
| Linux | 8.1.3, LGPL, with OpenH264 | Qt 6.12.1 |
| Windows | 9.0.2, shared, LGPL 3 or later, with OpenH264 | Qt 6.12.1 |

Mac image-library
replacements include libpng 1.6.59, libtiff 4.7.2, zlib 1.3.2 and
libjpeg-turbo 3.2.0; full notices accompany the rebuilt wheels. Linux and Windows native
components keep their exact Conda package notices and any applicable GNU
runtime exceptions. The source archive holds the source and the Conda recipe
of each one whose licence requires source to be offered, or whose notices had
to be taken from its source. OpenCV's upstream library version is 5.0.0
on all three platforms; the Mac wrapper uses the 5.0.0.93 packaging revision.

These statements concern the prepared runtimes, not older installers. The
previous Mac installer's GPL FFmpeg and the previous Linux wheel's FFmpeg
8.1.1/Qt 5.15.19 have been superseded. The Windows prepared runtime replaces the
PyPI wheel's older embedded FFmpeg; qualification applies to the actual built
artifact and its inventories, not other installers using the same OpenCV version.
See `docs/RELEASE_STATUS.md` for current artifact verification results.

## Components inside other components

Some bundled libraries contain third-party code that has no package of its
own. Their notices are added by the build, and the source of the LGPL and MPL
ones is in each release's third-party source archive at the path shown.

| Component | Inside | Packages | License | Source in the archive |
| --- | --- | --- | --- | --- |
| FFmpeg, Chromium's build | Electron, as a separate library | all | LGPL-2.1-or-later | `electron/` |
| [Symphonia](https://github.com/pdeljanov/Symphonia) 0.6 | Electron | all | MPL-2.0 | `electron/` |
| Rubik fonts | OpenCV | all | SIL Open Font License 1.1; The Rubik Project Authors | |
| WenQuanYi Micro Hei font | OpenCV | all | Apache-2.0; Google Corporation, WenQuanYi Board of Trustees and Qianqian Fang | |
| Berkeley SoftFloat 3c | OpenCV | all | BSD-3-Clause; The Regents of the University of California | |
| DLPack header | OpenCV's Python binding | all | Apache-2.0; DLPack contributors | |
| Carotene | OpenCV | macOS | BSD-3-Clause; NVIDIA Corporation | |
| [KleidiCV](https://gitlab.arm.com/kleidi/kleidicv) 26.03 | OpenCV | macOS | Apache-2.0; Arm Limited | `native/sources/` |
| zlib-ng 2.3.3 | Pillow | macOS | Zlib | |
| Intel IPP for OpenCV (ICV) 2026.0.0 | OpenCV | Windows, Linux | Intel Simplified Software License; binary only | |
| Intel ITT notify 3.25.4 | OpenCV | Windows, Linux | BSD-3-Clause, chosen from GPL-2.0-only or BSD-3-Clause | |
| CLAPACK | OpenCV | Windows | BSD-3-Clause. The Linux OpenCV uses the separate OpenBLAS library instead. | |
| [Eigen](https://eigen.tuxfamily.org/) 5.0.1 | OpenCV | Windows, Linux | MPL-2.0, with BSD and Apache-2.0 parts | `build/release-sources/` |
| FlatBuffers 25.9.23 | OpenCV's neural-network module | Windows, Linux | Apache-2.0; Google Inc. | |
| MSCR chi-square table; Annoy | OpenCV's features module | Windows, Linux | BSD-3-Clause, Per-Erik Forssen; Apache-2.0, Spotify AB | |
| nanoflann | OpenCV's alpha-matting module | Windows, Linux | BSD-2-Clause; Marius Muja, David G. Lowe, Jose Luis Blanco | |
| KAZE and AKAZE | OpenCV's extra-features module | Windows, Linux | BSD-3-Clause; Pablo Fernández Alcantarilla, Jesus Nuevo | |
| Video analytics object tracker; ADE | OpenCV's G-API module | Windows, Linux | MIT, Intel Corporation; Apache-2.0, Intel Corporation | |
| KinectFusion | OpenCV's RGB-D module | Windows, Linux | BSD-3-Clause; Anatoly Baksheev | |
| WeChat QR code reader, with ZXing | OpenCV | Windows, Linux | Apache-2.0; THL A29 Limited (Tencent), ZXing authors | |
| Material Design icons | OpenCV's Qt window | Windows, Linux | Apache-2.0; Google | |
| MLAS matrix kernels, from ONNX Runtime 1.26.0 | OpenCV's neural-network module | Linux | MIT; Microsoft Corporation | |
| Code from other projects in Qt Base (easing equations, MD4C, Unicode data, TinyCBOR and others) | Qt 6.12.1 | Windows, Linux | Each record, with its copyright notice and licence text, is in `qt-6.12.1-third-party-licenses.txt` beside Qt's LGPL text | Part of Qt's source, in `build/conda-sources/` |
| Rust crates | librsvg 2.62.4 (Windows only), rav1e 0.8.1 | Windows, Linux | Listed with their texts in each library's `THIRDPARTY.yml`; texts that list lacks are in the file beside it | The MPL-2.0 crates (cssparser, cssparser-color, cssparser-macros, dtoa-short, selectors), all in librsvg, are in `build/release-sources/` of the Windows source archive |

Intel IPP is not open source. Intel permits redistribution of the unmodified
binary with its licence, which is included.

Some upstream notice files describe every published build of their package,
not this one. OpenCV's `LICENSE-3RD-PARTY.txt` and NumPy's `LICENSE.txt` name
libraries, such as Qt 5 and OpenBLAS, that are in other builds of those
packages and may not be in this application. `native-inventory.json` lists the
native libraries that are in this package, and `runtime-build.json` gives its
OpenCV and FFmpeg build configuration.

The Windows and Linux rows are confirmed against those builds. A build stops
when no notice is recorded for a built-in part that OpenCV's build summary
names, for a module OpenCV builds, for a licence file that Conda's OpenCV
package installs, for a Qt library from outside Qt Base, or for a crate that a
Rust library lists without its text. Third-party code that none of those
reveals, such as code whose notice is only a comment in a source file, is not
detected.

The licence named for each library in `native-inventory.json` is the label
its Conda or Ubuntu package declares. Where a label is broader or narrower
than the library's own licence files, the files shipped in its notice folder
are the terms that apply.

Electron is a build of Chromium. Apart from FFmpeg and Symphonia, the source of
the components named in `LICENSES.chromium.html` is the Chromium tree at tag
152.0.7977.149 with the patches in the Electron 44.7.2 source. That tree is
not copied into the release; the licensing guide says where it is.

## Acknowledgements

Two licences ask for a statement in the documentation of software that
includes their code:

- This software is based in part on the work of the Independent JPEG Group.
  (libjpeg-turbo, on every platform.)
- Portions of this software are copyright © 2026 The FreeType Project
  (www.freetype.org). All rights reserved. (FreeType 2.15.0, on Windows and
  Linux.)

## Finding full notices and corresponding sources

Links in this file to `LICENSE` and `docs/` lead to the application source at
the release tag. In a packaged application the same files are in
`resources/licenses/`.

A collected notice file can have a number, or its component's name and
version, in front of its upstream name. Where one notice refers to another by
its upstream name, such as `README.ijg`, the file is the one beside it whose
name ends that way.

Packaged applications include the full notices and inventories under
`resources/licenses/` and `resources/backend/THIRD_PARTY_LICENSES/` (on macOS,
inside `OpenScope.app/Contents/Resources/`). Electron's exact Chromium notices
are retained in `resources/licenses/LICENSES.chromium.html`.

See [docs/LICENSING.md](docs/LICENSING.md) in the source checkout, or
`resources/licenses/LICENSING.md` in the application, for source-distribution and
library replacement/rebuild instructions. Binary releases must provide reviewed
third-party source assets alongside their installers. A generic upstream link
or a copy of a license alone does not complete those source obligations.

## Separately installed software

[Npcap](https://npcap.com/) is a separately installed Windows prerequisite under
its own license. These installers do not contain Npcap or claim redistribution
rights for it. Consult its license before changing that policy.

OpenScope is independent of Garmin. Hardware/product names describe
interoperability and do not imply endorsement.
