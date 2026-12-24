# Release status

## 0.2.0 release — 2026-12-24

The release packages were built on 2026-12-24 from the merge commit
`5307eef37e4809c48690f63d3d5d77b7b777b1bd`, which the tag `v0.2.0` names.
The [changelog](../CHANGELOG.md) describes the release. The
[validation record](VALIDATION.md) holds the checks made on these packages,
the maintainer's hardware checks and the GLS10 bench run.

Done since the candidate of 2026-12-23:

- the three checks-workflow jobs passed on the merge commit;
- the release packages were built from a clean checkout of it on macOS,
  Windows and Linux. Each passed its packaged check and the strict native
  notice check;
- the third-party source and notice ZIPs were made again on each platform.
  Each source archive names the merge commit, and none is marked as made
  from uncommitted files;
- the Linux archives had a fifth independent review. It found them fit to
  publish and suggested four corrections, which were made before the merge:
  D-Bus carries every licence text its notice points to, Qt's test and
  example files are no longer collected as notices, the licensing guide's
  library replacement steps say what differs on Windows and Linux, and the
  `third_party` README names the one macOS recipe file the Linux archive
  keeps. The published Linux archives differ from the reviewed ones in
  those four places and their first page only. They were not reviewed again;
- the maintainer checked each release package with the sonar;
- the tag `v0.2.0`.

Electron stays at 44.7.2 for this release with one accepted advisory,
recorded in the [dependency audit](DEPENDENCY_AUDIT.md). The packages are
unsigned, as for 0.1.0.

### Licensing findings — 2026-12-23

The macOS and Windows source and notice archives built from the merge commit
were reviewed independently against the packaged apps. Every pinned source
hash matched, and every library in the native inventories had an entry. The
review also found the gaps below. The packaging that produced the published
0.1.0 archives was the same, so they applied to that release too.

Each is now closed in the build itself, with a check that stops it returning.
"Notices the build adds" and "Sources beyond the native build" in the
[licensing guide](LICENSING.md) describe how.

| Finding | Now |
| --- | --- |
| Electron's own FFmpeg (LGPL) had no source in the archives | Its source at the revision Chromium pins, and Electron's patches and build settings, are in every source archive |
| Symphonia inside Electron (MPL) had no source statement | Its source as Chromium vendors it is in every source archive |
| No notice on macOS for Mantle, ReactiveObjC, NumPy's Dragon4, zlib-ng inside Pillow, or OpenCV's Carotene and KleidiCV | Upstream texts added; KleidiCV's source is in the macOS source archive. NumPy's lapack-lite and libdivide texts, missing in the same way, are added on every platform |
| PCRE2 and pugixml on Windows carried only a pointer to their licence, and libintl carried the GPL text | Their licence files now come from each package's verified source archive |
| 31 Rust crate entries under librsvg and rav1e read "NOT FOUND" | Texts recovered from the crates on crates.io and shipped beside each list |
| The MPL crates inside librsvg had no source statement | Their five source archives are in the Windows source archive. Linux does not bundle librsvg |

Preparing these fixes turned up one more gap of the same kind, which the
review had not listed: the Conda build of OpenCV on Windows compiles in Intel
IPP, Intel ITT, CLAPACK and Eigen, and shipped only OpenCV's own licence.
Their notices are added and Eigen's source (MPL) is in the source archive.

A second review of the corrected archives found three more, now also closed:

| Finding | Now |
| --- | --- |
| OpenCV's built-in Rubik fonts had no Open Font License text | Text added on every platform |
| Python's licence did not cover the third-party code compiled into the interpreter and standard library | `Doc/license.rst` and the HACL* notice of the exact Python version added on every platform |
| Qt on Windows carried only the LGPL text, not the notices for the other projects' code inside Qt Base | A file written from Qt's own attribution records is shipped beside the LGPL text |

A third review of the Windows archives added three small corrections, made
here but not yet confirmed by a Windows build: the FreeType and Independent
JPEG Group acknowledgements are now stated in `THIRD_PARTY_NOTICES.md`,
Graphite2's licence text comes from its source because its Conda package only
points to it, and the OpenCV row now says which package each platform uses.

The second review also asked for fuller attribution of the Rust crates that publish
no licence file. Each entry now gives the crate's repository as well as the
authors its `Cargo.toml` names. Three crates name no authors at all
(`mutants`, `r-efi`, `wit-bindgen-rt`); for those the repository is the only
attribution upstream provides.

Limits that remain:

- Electron's other Chromium components, including LGPL parts of Blink, are
  covered by naming the exact Chromium tag and shipping Electron's patches,
  not by hosting the Chromium tree.
- The Linux package was first built with these changes on 2026-12-23, as an
  AppImage and a DEB, and its archives were made the same day. The build's
  check corrected the Qt version stated for Linux (6.12.1, not 6.12.0), and
  reading the archive showed that Linux bundles neither librsvg nor OpenCV's
  CLAPACK, so the statements and sources for those are now Windows only.
  An independent review of the first Linux archives then found two notice
  faults that only Linux has. libuuid carried util-linux's GPL text although
  it is under the 3-clause BSD licence; its licence now comes from its
  source, with the copyright notices from its source files. libxcrypt's
  licence summary named BSD-licensed files without their terms; nothing in
  the app uses that library, so it is no longer packaged. A second review
  confirmed both and found that the Linux OpenCV compiles in part of MLAS,
  Microsoft's MIT-licensed matrix kernels, with no notice; the notice is now
  added and the build stops if OpenCV reports that part in a form with no
  recorded notice. Windows does not build it.
- A third review of the Linux archives found that OpenCV keeps the licences
  of third-party code inside its modules in separate files, which no package
  shipped: Berkeley SoftFloat and the DLPack header on every platform, and in
  the Conda builds the MSCR table, Annoy, KAZE and AKAZE, Intel's object
  tracker, KinectFusion and the WeChat QR reader. The WenQuanYi font that
  OpenCV embeds had no attribution. A fourth review added nanoflann, whose
  terms are only in the comments heading its two files in a module's
  third-party folder. All are now added. They are every
  licence file that OpenCV's build installs, every separate licence file
  in the modules of OpenCV and OpenCV-contrib 5.0.0 that are built, and the
  terms of the code in those modules' third-party folders. The build stops
  on another OpenCV version, on a module that has not been checked, or when
  Conda's OpenCV package installs a licence file with no entry.
- Conda's recipe for the GNU runtime libraries on Linux also downloads GMP,
  MPFR, MPC, ISL and gettext. Those are prerequisites for building the
  compiler itself (the recipe turns native-language support off, so gettext
  is not used). None of them supplies code to the runtime libraries the app
  ships, and they are not in the source archive. The retained GCC source
  names the exact archives in `contrib/prerequisites.sha512`, and holds
  libquadmath's own GMP-derived code.
- Copyright lines that appear only at the top of individual source files are
  not reproduced one by one, with the exception of libuuid on Linux. Each
  component's own licence files are shipped. For the components whose
  licence requires source to be offered, the complete source, which holds
  every such line, is in the source archive; for the others, such as OpenCV
  and Python, it is upstream at the version named. A third review named
  examples: on macOS, files in FFmpeg
  (`jpeg2000htdec.c`, `uuid.c`), OpenCV (`stackblur.cpp`, `phasecorr.cpp`) and
  Python's copy of Expat; on Windows, the LGPL libraries whose Conda packages
  carry the licence text without a copyright line (FriBidi, gdk-pixbuf, LAME,
  GLib, libiconv, libintl, Pango); on Linux, GLib, libiconv and libnsl. FFmpeg 8.1.3 has about 100 such files and
  OpenCV's modules about 760.
- Three Rust crates name no authors (`mutants`, `r-efi`, `wit-bindgen-rt`), so
  their entries give only the repository. They are for UEFI, WASI and test
  tooling and are probably not built into the Windows libraries; that has not
  been confirmed.
- The 0.1.0 archives already published are unchanged.

The same review found compiled Python files, Finder files, unrelated
documents and the build machine's folder names in the archives. Those are
fixed, with checks that stop them returning; see "What the archives hold" in
the [licensing guide](LICENSING.md).

## 0.1.0 checkpoint — 2026-10-15

The maintainer confirmed on 2026-10-15 that all offered packaged apps have been
tested with sonar hardware: macOS Apple Silicon DMG, Windows x64 EXE, and Linux
x64 DEB/AppImage. Linux has the same beta status as the other platforms. Installers
are unsigned and request administrator rights for networking. Sonar disable and
range-control issues remain documented. Separate notice ZIPs are optional because
notices ship inside the apps; corresponding third-party sources remain release assets.

## Verified Mac build

- Installer: `dist/OpenScope-0.1.0-arm64.dmg` (unsigned).
- Its packaged backend passed startup, authenticated lifecycle, shutdown, and
  strict native notice verification. No unresolved native notices remain.
- Python 3.12.15 / OpenSSL 3.6.5; Electron 44.7.2.
- OpenCV 5.0.0 rebuilt with LGPL FFmpeg 8.1.3, libpng 1.6.59,
  libtiff 4.7.2, zlib 1.3.2 and libjpeg-turbo 3.2.0.
- Pillow 12.3.0 retains its upstream codecs/fonts, with its PNG/TIFF libraries
  replaced and ABI symbol checks retained. The replacement dependencies use
  private linkage so unrelated `/usr/local` libraries cannot be picked up.
- AVI/MKV encode/decode is pixel-exact FFV1. MP4/M4V still encode H.264 using
  VideoToolbox outside the restricted execution sandbox. JPEG/PNG checks pass.
- Final patched-Python regression: 224 tests passed, one skipped. All 52 desktop
  tests passed. Evidence is retained in `build/native-security/logs/`.
- Mac third-party source/recipe and notice ZIPs have been generated in `dist/`.

On 2026-10-15 the DMG was rebuilt again after the Windows/shared-source fixes.
Packaged startup/shutdown, strict notices and actual frozen OpenCV media checks
passed. Rebuild log: `build/mac-final-rebuild-20261015.log`; media evidence:
`build/mac-final-frozen-media-20261015.json`. Compiler/freezer output folders and
the generated source ZIP were cleared for disk space, then regenerated; the
patched native runtime, source inputs and original working DMG were retained
until the new installer completed.

## Linux verification

`build/native-conda` contains Python 3.12.15, NumPy 2.0.2, Pillow 12.3.0,
OpenCV 5.0.0 / Qt 6.12.1, patched PNG/TIFF/OpenSSL, and an LGPL FFmpeg
8.1.3 rebuild with OpenH264. The initial Conda FFmpeg 8.1.2 was replaced before
packaging. Exact Conda records/cache and replacement source hashes are retained.

The Linux backend and AppImage have built. The packaged controller lifecycle
passes, native notice coverage is complete, and the actual frozen OpenCV library
passes FFV1 AVI/MKV, H.264 MP4/M4V, JPEG/PNG and offscreen Qt window checks.
The AppImage was rebuilt from the final source on 2026-10-15. All 224 Python
tests pass (one skipped), as do all 52 desktop tests.
Packaging excludes unused GNU Readline after checking retained native dependencies. Log:
`build/linux-backend-package.log`. Native build log: `build/linux-runtime-build.log`.
Linux source/notice ZIPs have been generated from retained Conda sources and
exact matching Ubuntu source revisions. The maintainer has since confirmed
physical desktop and sonar testing for both Linux packages; the automated
offscreen GUI check itself does not exercise a physical desktop or sonar device.
Current evidence: `build/linux-final-rebuild-20261015.log`,
`build/linux-python-final-tests.log`, `build/linux-desktop-final-tests.log`,
`build/linux-final-packaged-smoke.log` and `build/linux-final-frozen-media.json`.

## Windows verification — 2026-10-15

`build/native-conda` contains Python 3.12.15, OpenCV 5.0.0 / Qt
6.12.1, Pillow 12.3.0, OpenSSL 3.6.5, PNG 1.6.59, TIFF 4.7.2 and shared LGPL
FFmpeg 9.0.2. The actual avutil DLL reports LGPL v3+ with GPL disabled.

Runtime media acceptance passes FFV1 AVI/MKV, H.264 MP4/M4V, JPEG/PNG and Pillow.
Windows Python regression passes 223 tests with two Unix-only cases skipped.
Desktop regression passes 49 tests with three Unix-only cases skipped (52 total).
The same source passes 224 Python tests (one skipped) and 52 desktop tests on Mac.

Fixed Windows PNG publication: flushing a read-only descriptor fails on Windows;
atomic image writes now flush a writable descriptor. Recovery journal writes
close the temporary file before replacement. Other fixes make tests explicit
about POSIX APIs, permissions, UTF-8, line endings and platform temporary paths.
`.gitattributes` preserves upstream notice bytes so their recorded hashes also
match Windows checkouts. Conda receipt scans are cached per collector process.

The final backend and unsigned NSIS installer built successfully after these fixes:
`dist/OpenScope Setup 0.1.0.exe` (347,030,618 bytes). All 310 packaged native
libraries match their audited input SHA-256 hashes, and no unresolved native
notices remain. Packaged startup, authenticated API, settings persistence, restart
and shutdown passed. The actual frozen OpenCV extension passed FFV1 AVI/MKV,
H.264 MP4/M4V, JPEG/PNG and offscreen Qt window checks. The media check confirms
the loaded FFmpeg DLLs are the packaged copies, rather than build-prefix copies.
Offscreen Qt reports missing font-directory/size-hint messages; the check exits
successfully. The maintainer subsequently confirmed Windows desktop and hardware
operation.

Required native sources are retained, including exact FreeType and Qt archives.
Official alternate endpoints resolved mirror certificate failures; certificate
validation and recipe checksums remained enabled. The source/notice packager is
`scripts/package_windows_sources.py`. Preserve `build/conda-sources/`,
`build/conda-source-notices.json`, `build/conda-explicit.txt` and the package cache.
Source/notice ZIPs were generated alongside the installer in Windows `dist/`.

Logs on Windows: `build/windows-build-final.log`, `build/windows-sources.log`,
`build/windows-python-tests-final.log`, `build/windows-desktop-tests-final.log`,
`build/windows-packaged-smoke.log`, `build/windows-packaged-native-hashes.log`
and `build/windows-frozen-media.json`. The smoke-test CLI now resolves relative
resource paths before changing the backend working directory. The initial hung
diagnostic runner and its children were stopped; the corrected tests exit normally.
The source changes are recorded on `release/desktop-preparation`; native build
profiles, caches and installers remain local build outputs. The GitHub workflow
was updated but not executed. On 2026-10-15 the user confirmed Mac and Windows
work with the hardware, and subsequently confirmed both Linux packages tested too.

See the [build guide](BUILD.md) for platform prerequisites and commands.

## Preserved source and remaining limits

`dist/OpenScope-0.1.0-release-source.tar.gz` preserves the earlier Mac/Linux source
snapshot. `dist/OpenScope-0.1.0-windows-remediation-source.tar.gz` preserves the
current source, including new untracked scripts/docs; it is copied to Windows
`dist/` too. `build/windows-remediation.patch` and `build/windows-remediation-status.txt`
record the working changes before they were committed. The release-preparation
branch contains the build recipes and shared fixes; installers and prepared
native runtimes are excluded from Git. Existing prepared machines can reuse
their validated runtime after pulling; fresh machines must run runtime preparation.
`dist/OpenScope-0.1.0-final-source.tar.gz` is the final Mac/Linux source snapshot,
including the updated platform checkpoints. It is also retained in Linux `dist/`.

The Mac is unsigned. Linux was built/tested on Ubuntu 24.04; other distro
compatibility is not established by these tests. Physical desktop and hardware
operation have since been confirmed by the maintainer.
One unfixed moderate sprintf-js advisory remains in the npm build-tool tree
(eight dependent audit entries); those modules are not packaged in the app.
Windows is also unsigned. The user confirmed Mac, Windows, and both Linux packages
work with hardware. The original opaque Windows FFmpeg blocker has been resolved
for the prepared runtime and this verified packaged backend.
