# Licensing and third-party redistribution

## Scope and attribution

OpenScope's own source is distributed under the root [MIT License](../LICENSE).
Dependencies keep their original licenses and copyright notices. A package
manager's single license label does not describe every native library inside
a wheel or installer. The release includes the full collected notices, not just
the summary in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

OpenScope is a joint release by Mourad Derbedrosian and MAHobley, published
through the `mahobley` GitHub account. Their project contributions are released
under MIT; retain [the author credits](../AUTHORS.md) when exporting a fresh
repository. Third-party code and artwork retain any separate upstream terms.

OpenScope is independent of Garmin. Product names describe interoperability;
no Garmin endorsement or ownership of Garmin software is claimed. Npcap is
separately installed by Windows users and is not redistributed by this project.

## Files shipped with an application

Paths are relative to Electron's `resources/` directory (macOS:
`OpenScope.app/Contents/Resources/`).
Relative Markdown links refer to the source checkout; the table identifies
the corresponding files in a packaged copy.

| Path | Contents |
| --- | --- |
| `licenses/OpenScope-LICENSE` | OpenScope MIT terms |
| `licenses/AUTHORS.md` | Joint author and release attribution |
| `licenses/THIRD_PARTY_NOTICES.md` | Dependency attribution summary |
| `licenses/LICENSING.md` | This guide and library replacement instructions |
| `licenses/Electron-LICENSE` | Electron copyright and MIT terms |
| `licenses/LICENSES.chromium.html` | Notices from the exact Electron runtime |
| `licenses/reference/` | Standard licence texts, the upstream notices that the build adds on this platform, and the lists that say where each is used |
| `backend/THIRD_PARTY_LICENSES/inventory.json` | Installed Python package versions and collected notice paths |
| `backend/THIRD_PARTY_LICENSES/native-inventory.json` | Exact frozen native input hashes, owners, and notice coverage |
| `backend/THIRD_PARTY_LICENSES/native/` | Collected operating-system/Conda native-library notices |
| `backend/THIRD_PARTY_LICENSES/runtime-build.json` | Python/OpenCV build details and inspectable FFmpeg version/configuration |
| `backend/THIRD_PARTY_LICENSES/<package>-<version>/` | Upstream package metadata, copyright notices, licenses, and exceptions |
| `backend/THIRD_PARTY_LICENSES/<package>-<version>/supplements/` | Licence texts the package's own files leave out, added by the build |

Python wheels sometimes omit notices. The collector supplies the pinned
pyserial 3.5 upstream notice from `third_party/notices/` and fails for other
packages without a collected license file. Other gaps are covered under
"Notices the build adds" below. Linux builds retain distribution
libpcap notices; set `SONAR_LIBPCAP_NOTICES` to the complete matching notice file
on distributions without `/usr/share/doc/libpcap*/copyright`.

### Notices the build adds

Some components are distributed without all of their licence texts. The build
adds the missing upstream texts and stops when it finds a gap that nothing
recorded fills. The texts are in `third_party/notices/`, each with its origin
and SHA-256 in `third_party/license-origins.json`.
`third_party/notice-supplements.json` says which build each one belongs to and
why it is needed.

| Gap | What the build does |
| --- | --- |
| Python's own licence does not cover the third-party code compiled into the interpreter and standard library (Mersenne Twister, SipHash, dtoa, HACL* and others) | Adds `Doc/license.rst` and the HACL* notice from the source of the exact Python version. Another version stops the build until they are confirmed for it. |
| A Python package's licence file points to texts the package does not ship (NumPy's Dragon4, lapack-lite and libdivide; zlib-ng inside the macOS Pillow wheel) | Copies the recorded texts into the package's `supplements/` folder. A different package version stops the build until the texts are confirmed for it. |
| OpenCV's build compiles in third-party code that its summary names (Carotene and KleidiCV on macOS; the WenQuanYi font everywhere; Intel IPP, Intel ITT and Eigen in the Conda builds, CLAPACK on Windows, and the MLAS kernels on Linux) | Reads OpenCV's build summary and copies the notice for each part it names into OpenCV's `supplements/` folder. A part or version with no entry stops the build. |
| OpenCV's modules hold third-party code with its own licence file (SoftFloat in the core, the Rubik fonts, the DLPack header, and in the Conda builds the MSCR table, Annoy, nanoflann, KAZE and AKAZE, Intel's object tracker, KinectFusion, the WeChat QR reader and others) | Reads the list of modules that were built and copies each one's recorded texts into the same folder. Another OpenCV version, or a module that has not been checked, stops the build. So does a licence file that Conda's OpenCV package installs and no entry accounts for. |
| A Conda package's licence folder holds only a pointer, the wrong text or some of the texts (PCRE2, pugixml, Graphite2, libintl, libuuid, D-Bus) | Takes the licence files from the package's verified source archive instead, and keeps that archive with the other retained sources. |
| A Rust library's `THIRDPARTY.yml` records a crate's licence text as "NOT FOUND" (librsvg, rav1e) | Ships the recovered texts beside the list. `scripts/recover_conda_crate_licenses.py` writes them from the crates as published on crates.io. A crate with no recorded text stops the build. |
| Conda's Qt package ships only the LGPL text, though Qt Base holds code from many other projects (the easing equations, MD4C, the Unicode data and others) | Ships beside it the file that `scripts/recover_conda_qt_notices.py` writes from the attribution records in Qt's own source. Another Qt version, or a Qt library or plugin from outside Qt Base, stops the build. |
| A library's licence file names no copyright holder, and its BSD terms ask for the holders' notices to accompany the binary (libuuid, on Linux) | Ships beside the licence the file that `scripts/recover_conda_copyright_lines.py` writes from the notices at the top of the library's source files. Another version of the library stops the build. |
| A library that nothing in the app uses is collected with the Linux runtime (GNU Readline, libxcrypt) | Leaves it out of the package, after checking that no library kept in the package depends on it. |
| A native library's only notice is a line or two that points elsewhere | Leaves the library open for review, which fails a release build. |
| A framework in the Mac app has no notice in Electron's own file (Mantle, ReactiveObjC) | Packaging requires the recorded notice and rejects any framework it has no notice for. |

When a build stops on one of these, find the component's licence at the exact
version being built, add or replace the text under `third_party/notices/`,
record its origin, and update the entry. Put a text that only one platform
uses in the `macos`, `linux`, `windows` or `conda` folder so that the other
platforms do not carry it. For a Rust library, run the recovery script on the package's
`THIRDPARTY.yml` and review what it wrote:

```bash
python scripts/recover_conda_crate_licenses.py librsvg 2.62.4 \
  build/THIRD_PARTY_LICENSES/native/librsvg-2.62.4/1-THIRDPARTY.yml
```

Most of the crates concerned publish no licence file at all. For those the
recovered entry names the authors given in the crate's `Cargo.toml`, its
repository, and the standard text of the licence it declares.

For Qt, run the recovery script on the Qt source archive that the build
retains. It takes about a minute:

```bash
python scripts/recover_conda_qt_notices.py 6.12.1 \
  build/conda-sources/qt-everywhere-src-6.12.1.tar.xz
```

Then set the new version and file in the `conda_embedded` entry of
`third_party/notice-supplements.json`. The file lists every record under
`qtbase/src` except those Qt builds only for Android, macOS, iOS or
WebAssembly or only to test itself. It keeps the records for libraries that
Conda's Qt takes from separate packages, such as zlib and FreeType, so that
the list matches Qt's.

For a library whose copyright notices are only in its source files, run the
recovery script on the source archive that the build retains, naming the
library's folder in that source and the libraries built from it, and set the
new version and file in its `conda_embedded` entry:

```bash
python scripts/recover_conda_copyright_lines.py libuuid 2.42.4 \
  build/conda-sources/v2.42.4.tar.gz libuuid/src --libraries uuid \
  --url https://github.com/util-linux/util-linux/archive/refs/tags/v2.42.4.tar.gz
```

Each build also drops, from `build/conda-sources/`, the sources it retained
for packages that the app no longer bundles, so a source archive holds only
what its own build needs.

After either script, record the new file's SHA-256 in
`third_party/license-origins.json`.

Native ownership is resolved from installed Python files, Conda package records
and cached notices, Debian/Ubuntu package records, or (on macOS) the exact
Homebrew input keg's notices, receipt and retained formula. Homebrew ownership
and collected notices do not prove corresponding-source or patch completeness.
Other packaging systems,
missing package caches, and Windows vendor runtime DLLs can need manual notice
collection. `needs-review` entries are release blockers, not cleared licenses.
Inventory collection does not itself prove that source-distribution obligations
are satisfied.

Packaging and packaged-app verification enforce strict native notice coverage
on all platforms. They also compare the backend inventory with current source
requirements, require Python 3.12.15+ within 3.12, and reject inspected FFmpeg
GPL/nonfree configurations. An enabled FFmpeg runtime without recorded license
inspection is rejected too. The standalone notice CLI retains its diagnostic
mode; use `--strict-native` for a release check.

The earlier macOS installer audit found GPL-enabled FFmpeg 7.1.1 with mismatched
wheel notices. The replacement Mac build uses source-built LGPL FFmpeg 8.1.3;
its complete LGPL text, source archives, configuration and build scripts are
retained. Patched Pillow libraries have separate full replacement notices.
Mac source-built Python/OpenSSL ownership is matched to exact binary and notice
hashes. Linux's prepared Conda runtime retains package receipts and source recipes;
its rebuilt FFmpeg is recorded as a source replacement, not as the original Conda
8.1.2 binary. Windows now has a separate Conda recipe with shared LGPL v3+
FFmpeg 9.0.2, avoiding the previous wheel's opaque embedded runtime. Interactive
installer and hardware qualification remains separate. Current results are in
[RELEASE_STATUS.md](RELEASE_STATUS.md).

## Corresponding library sources

The project's release policy is to accompany binary downloads with the complete
corresponding source for redistributed copyleft libraries, including applicable
patches, configuration, and build scripts. Host those sources beside the binary
assets on the same GitHub release. A generic upstream homepage or the automatic
OpenScope source archive alone is insufficient for this policy. We do not rely
on a promise to supply source later.

1. Build each offered platform from the reviewed OpenScope tag. Retain the exact
   dependency wheels, installer hashes, Python/Node versions, and build recipes.
2. Review `inventory.json`, `native-inventory.json`, and `runtime-build.json`.
   Include wheel-vendored libraries and automatically copied native dependencies.
3. Obtain exact matching sources for zeroconf and bundled FFmpeg, Qt, GNU runtime
   libraries, and other copyleft native libraries present in that platform build.
   Preserve their own licenses and notices. Include the dependencies needed to
   rebuild those libraries, and document any system-library exclusions used.
4. Retain upstream wheel recipes, patches, and post-processing steps such as
   auditwheel/delocate library renaming. A matching upstream version number alone
   does not establish correspondence with a patched binary.
5. Use `python scripts/prepare_license_sources.py --output build/license-sources`
   to download and hash the manifest's pinned Python sources and observed Linux
   FFmpeg/Qt source archives. Its report deliberately
   leaves correspondence review open. Extend the manifest/release source inventory
   to cover every copyleft component in the final native inventory.
6. Package reviewed source archives, recipes, modifications, and the completed
   source inventory into `OpenScope-<version>-<platform>-third-party-sources.zip`.
   Full notices already ship inside each app. A separate
   `OpenScope-<version>-<platform>-notices.zip` is optional for convenient review;
   users do not need it to install or run the app.

The Python source entries of `third_party/source-manifest.json` match the
pinned versions. Its FFmpeg 8.1.1 and Qt 5.15.19 entries describe the OpenCV
wheel that the earlier Linux build used; no current package bundles them. The
FFmpeg and Qt in today's packages are the ones in the table of
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md), which each build checks.

### Recording source-matching evidence

Run the review using the Python environment whose packages were frozen:

```bash
build/packaging-venv/bin/python scripts/review_license_sources.py \
  --sources build/license-sources \
  --notices build/licensing/linux-x64/resources/backend/THIRD_PARTY_LICENSES \
  --output build/licensing/linux-x64/source-review.json
```

This profile checks Linux x86_64 installed wheel hashes, zeroconf source files,
OpenCV packaging patches, and FFmpeg recipe arguments. It fails on changed
dependency/source files and records uncompleted binary rebuilds explicitly.
Use `--native-toc <COLLECT-00.toc>` to compare OS native inputs with their
installed Debian/Ubuntu package checksums as well as the freeze input hashes.

This review script was written for the earlier Linux build that used the
OpenCV wheel, and its OpenCV and FFmpeg checks describe that wheel. The Linux
package is now built from the prepared Conda runtime, whose sources
`scripts/prepare_conda_sources.py` retains. What the script still provides is
the step below.

### Ubuntu sources for the Linux package

A few libraries in the Linux app come from the build machine's Ubuntu packages
and not from Conda: libpcap and the libraries it loads. After building the
app, on the Ubuntu build machine, run:

```bash
build/native-conda/bin/python scripts/prepare_linux_ubuntu_sources.py
```

It reads those libraries from the build's native inventory, fetches Ubuntu's
signed `deb-src` indexes for the machine's release into a private folder under
`build/licensing/linux-x64/`, and downloads each exact source version with its
distribution patches to `build/license-sources/ubuntu`, checking every file
against the SHA-256 in the index. The machine's own APT configuration is not
changed and no administrator rights are needed. If an installed revision is
no longer indexed the script stops; obtain its exact source from an official
archive instead of substituting a newer version. These records belong to the
specific build.

### Prepared Mac native source asset

After building and verifying the Mac app, run:

```bash
python3.12 scripts/package_macos_sources.py
```

This verifies the retained native source hashes and creates a source/recipe ZIP
and a notices ZIP under `dist/`. It includes the original Pillow replacement
input, exact patched library sources, the OpenCV packaging patch, zeroconf
source, and the local build recipes/configuration. Publish the source/recipe ZIP
with the matching installer and application source tag; the separate notices ZIP
is optional because notices are embedded in the app. Keep the local runtime profile and source
inputs; a package version alone does not identify these rebuilt wheels.

For the Linux and Windows Conda runtimes, `scripts/prepare_conda_sources.py` reads the actual
native inventory and retains matching source archives, full recipes/patches,
package receipts and any recovered notices. Run it using Conda's Python (which
provides `ruamel.yaml`). Retain its `build/conda-source-notices.json` evidence and
`build/conda-sources/` directory. An upstream recipe with only an MD5 checksum is
recorded as such alongside an observed SHA-256; this is not signature validation.
Source downloads retain certificate validation and verify recipe checksums before
publication into the cache. The collector can retry FreeType and Qt downloads
through their official alternate release endpoints when a mirror is unavailable.
The retained source of a package is the source its recipe names. Conda's recipe
for the GNU runtime libraries on Linux (libgcc, libstdc++, libgomp, libgfortran)
also runs GCC's `contrib/download_prerequisites`, which fetches GMP, MPFR, MPC,
ISL and gettext. Those are prerequisites for building the compiler itself: GCC
treats them as host libraries, and the recipe turns native-language support
off, so gettext is not used. None of them supplies code to the runtime
libraries the app ships, so they are not retained;
`contrib/prerequisites.sha512` in the retained GCC source names the exact
archives. libquadmath's own multi-precision code, which derives from GMP, is
part of the GCC source and is retained with it.
For Linux, record the runtime's packages, fetch the Ubuntu sources as described
above, and package:

```bash
conda list --prefix build/native-conda --explicit > build/conda-explicit.txt
build/native-conda/bin/python scripts/prepare_linux_ubuntu_sources.py
build/native-conda/bin/python scripts/package_linux_sources.py
```

For Windows, retain `build/conda-explicit.txt` and run
`build/native-conda/python.exe scripts/package_windows_sources.py` from the
repository root. Publish its source/recipe ZIP beside the matching installer;
the separate notice ZIP is optional because notices are embedded in the app. The Windows FFmpeg DLL reports LGPL v3+; its package metadata's broader
LGPL label does not override the actual build's terms.

### Sources beyond the native build

`third_party/release-sources.json` lists the sources that the native build
recipes do not retain themselves. The packaging scripts fetch each one, check
it against a pinned digest, and add it to the source archive:

| Source | In the archive at | Why |
| --- | --- | --- |
| Electron's FFmpeg, at the revision Chromium pins | `electron/` | LGPL 2.1 or later. It ships as a separate library (`libffmpeg.dylib`, `ffmpeg.dll`, `libffmpeg.so`) that can be replaced. |
| Electron's own source | `electron/` | Holds Electron's patches to FFmpeg and Chromium (`patches/`) and its build settings (`build/args/`). |
| Symphonia, as Chromium vendors it | `electron/` | MPL 2.0 audio decoding compiled into Electron. |
| KleidiCV (macOS) | `native/sources/` | OpenCV's build downloads it and compiles it in. |
| Eigen (Windows, Linux) | `build/release-sources/` | MPL 2.0 header library compiled into the Conda build of OpenCV. |
| Five Rust crates (Windows) | `build/release-sources/` | The MPL 2.0 crates compiled into librsvg, which only the Windows package bundles. |

An archive that its server generates on request, such as a tag archive, is not
the same bytes on every download. Those are pinned by a digest over the names
and contents of their files instead of the archive's own SHA-256.

Packaging stops if the installed Electron is not the version these entries
are for, or if a Rust library in the build contains a crate offered only under
a copyleft licence whose source is not listed for that platform. After an Electron upgrade, take
the Chromium version and the framework revisions from the new release's `DEPS`
file, and the FFmpeg revision from Chromium's `DEPS` at that tag, then run
`python scripts/release_sources.py` to print the new digests.

**The rest of Chromium.** Electron is a build of Chromium, and
`licenses/LICENSES.chromium.html` lists every component compiled into it.
Besides FFmpeg and Symphonia these include LGPL parts of the Blink engine and
other MPL-licensed code, all inside the one Electron binary. OpenScope ships
the official Electron release unmodified. The source of those parts is the
Chromium tree at the tag recorded in `third_party/release-sources.json`
(`https://chromium.googlesource.com/chromium/src/+/refs/tags/<tag>`) with the
patches in the Electron source that the archive carries. The Chromium tree is
several gigabytes and is not copied into the release. This is the one place
where the exact upstream revision is named instead of the source being hosted
beside the binaries.

### What the archives hold

All three packaging scripts write through `scripts/release_archive.py`, so the
archives follow the same rules on every platform:

- A source archive holds the source inputs, the build records, the build
  scripts and pinned inputs for its own platform, the build and licensing
  guides, and a `README.md` that says where each of these is. Scripts and
  runtime definitions named for another platform are left out unless that
  platform's runtime profile pins them.
- A notices archive is a copy of the app's `resources/licenses` and
  `resources/backend/THIRD_PARTY_LICENSES` folders. Where the backend folder
  repeats a file from `licenses` byte for byte, it is written once.
- The app's `reference` folders, and so the notices archive, hold the texts for
  their own platform. A file under `third_party/` whose path contains `macos`,
  `windows`, `linux` or `conda` is left out of the platforms it does not name.
- Bytecode, `__pycache__` folders, Finder and Explorer files, and patch
  leftovers are never written.
- Build records name the checkout as `<openscope>` and the builder's home
  folder as `<home>`. An archive that would still name either folder is deleted
  and the script fails. Hashes recorded for a rewritten record are those of the
  original on the build machine. `rewritten-records.json`, at the top of the
  archive, lists each rewritten record with the SHA-256 of the original and of
  the archived copy.
- A source archive made from a checkout with uncommitted changes says so in
  its `README.md`. A release archive must not carry that line.

Packaging applies the same checks to the notice folders inside the app, and
compares the FFmpeg and Qt versions stated in `THIRD_PARTY_NOTICES.md` with the
build. The native libraries themselves are not rewritten: a library compiled on
the build machine can still contain the folder it was configured in.

New packaging work keeps to these rules. They are listed for contributors in
[CONTRIBUTING.md](../CONTRIBUTING.md).

## LGPL library replacement and rebuilding

Users may modify the LGPL components and reverse engineer the combined software
as needed to debug those modifications, as permitted by the applicable licenses.
OpenScope adds no EULA term restricting those rights.

The backend is a PyInstaller **onedir** bundle with separate native libraries,
not an encrypted or integrity-locked runtime. Native libraries normally live in
`resources/backend/_internal/`; extension modules are in their package folders.
On Windows and Linux the Qt plugins are under
`resources/backend/_internal/qt6/plugins/`; a wheel-based OpenCV keeps them
under `cv2/qt/plugins/`. LGPL Python modules can be inside
the executable's Python archive, so copying a `.py` beside it is not guaranteed
to replace them. Rebuild from source when changing those modules.

To rebuild with a modified library:

1. Obtain the matching OpenScope tag and that release's third-party source assets.
2. Follow [BUILD.md](BUILD.md) on the same OS/architecture. Modify the library
   source and build a compatible wheel or shared library using the recorded recipe.
3. Put the modified component where the build takes it from, keeping its
   version metadata, notices and library names consistent:
   - **A Python package such as zeroconf:** build a wheel and replace the
     package's pinned line with the wheel's absolute path. The line is in
     `backend/requirements.txt` on macOS and in
     `backend/packaging/requirements-conda.txt` on Windows and Linux.
   - **macOS native libraries (FFmpeg, OpenCV, the image libraries):** they are
     built from the archives in the source asset's `native/sources/` folder,
     which a checkout keeps in `build/native-security/sources/`. The build
     unpacks each archive into `build/native-security/work/` once and reuses
     that tree, so edit the unpacked tree there. An archive that no longer
     matches its hash in `third_party/macos-native-sources.json` is rejected;
     to build from a changed archive, update that hash as well. Then run
     `python3.12 scripts/prepare_macos_runtime.py --rebuild`. The application
     build installs the wheels that run produces.
   - **Windows and Linux native libraries (FFmpeg, OpenCV, Qt and the rest):**
     they come from the Conda environment in `build/native-conda`, not from
     `pip`. Replace the library in that environment with a compatible build
     before running the application build. On Linux, FFmpeg is rebuilt from
     source by `scripts/finish_linux_runtime.py`.

     The build checks that environment against the record made when it was
     prepared, `build/native-runtime.json`: the hashes of Conda's install
     records, of the interpreter and of the recipe files, and on Linux of the
     rebuilt FFmpeg libraries. Replacing a library file in place leaves the
     record valid, except for those seven FFmpeg libraries on Linux, whose
     own hashes are in the record. Installing a modified Conda package changes its install
     record, and the build then stops until the record is written again. On
     Linux, `build/native-conda/bin/python scripts/finish_linux_runtime.py`
     writes it again. That script also rebuilds FFmpeg, from the tree unpacked
     at `build/native-security/work/ffmpeg-8.1.3`, so make FFmpeg changes
     there. On Windows the record is written by
     `scripts/prepare_windows_runtime.py`, which runs only when the record is
     absent and also updates the environment to
     `third_party/windows-runtime.yml`; that path has not been exercised with
     a modified package.
4. Run the native application build. On macOS `scripts/build_backend.py` creates
   a fresh environment each time, so installing only into an old build
   environment is insufficient. On Windows and Linux it uses the prepared Conda
   environment, `build/native-conda`, as it is.
   For Linux libpcap, select/install the modified library for the build process
   and supply its updated notice file with `SONAR_LIBPCAP_NOTICES`.
5. Verify the resulting bundle loads the replacement and passes startup,
   recording, and shutdown checks. Preserve license notices and mark library
   modifications in the source asset.

Compatible shared libraries may also be replaced in an unpacked **test copy**.
Preserve the filenames/ABI required by dependent binaries. macOS changes can
invalidate signatures; use a locally rebuilt/ad-hoc-signed copy and the normal
local authorization flow. On Windows, separately installed Npcap is governed by
its own terms. Do not claim library replacement was tested until it has been
exercised for the released platform.

## Release review record

See [the current preparation record](LICENSING_REVIEW.md) for completed work
and the exact remaining artifact checks.

For each platform, retain a record with: OpenScope tag/commit, installer SHA-256,
notice/source asset names and hashes, all native inventory entries, exact source
revisions and patches, library build recipes, review of GPL/LGPL compatibility,
and a successful library replacement/rebuild check. Resolve all missing notices
and corresponding sources before publishing the binary assets.

Our current work completes the notice/documentation machinery. It does not sign
off on future installers or a source archive
whose correspondence has not been reviewed. Existing installers built before the
Scapy migration must be replaced rather than relabeled.

## Upstream references

- [OpenCV wheel licensing and bundled FFmpeg/Qt](https://github.com/opencv/opencv-python#licensing)
- [FFmpeg licensing and redistribution guidance](https://ffmpeg.org/legal.html)
- [LGPL 2.1, especially sections 4 and 6](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html)
- [Qt 5 LGPLv3 terms](https://doc.qt.io/archives/qt-5.15/lgpl.html)
- [PyInstaller's distribution exception](https://pyinstaller.org/en/stable/license.html)
- [Npcap's own license](https://github.com/nmap/npcap/blob/master/LICENSE)
