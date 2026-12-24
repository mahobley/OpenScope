# License reference files

These files preserve upstream terms; their presence does not apply GPL/LGPL to
OpenScope's own MIT-licensed source. Each dependency remains under its own terms.

- `notices/pyserial-3.5-LICENSE.txt` is the unmodified, version-matched upstream
  license and copyright notice. The published pyserial 3.5 wheel omits this file,
  so the build collector uses this checked-in copy.
- `licenses/` supplies complete Apache-2.0, GPLv2/v3, LGPLv2.1/v3 and MPL-2.0
  texts for bundled components whose notices refer to them. LGPLv3
  distributions must also include the GPLv3 text; both are provided.
- The other files in `notices/` are upstream licence texts that a bundled
  component's own package leaves out. `notice-supplements.json` says which
  component and build each one is for, and the licence collector adds them.
- A path with `macos` or `conda` in it is used only by the macOS build or only
  by the Conda builds (Windows and Linux), and is left out of the other
  platforms' apps and archives. `linux` or `windows` in a path limits it to
  that one platform. The exception is a recipe file that a platform's runtime
  record pins: `macos-native-sources.json` also gives the FFmpeg source for
  the Linux build, so it stays in the Linux archive.
- `license-origins.json` records download origins and SHA-256 hashes of these
  reference files. Check these hashes when updating their contents.
- `release-sources.json` pins the sources that each release's source archive
  carries beyond what the native build retains: the LGPL and MPL parts of the
  Electron shell, and code compiled into other libraries.
- `source-manifest.json` identifies exact sources for the pinned Python packages.
  Its FFmpeg 8.1.1 and Qt 5.15.19 entries describe the OpenCV wheel that an
  earlier Linux build used and are in no current package. It is an input to
  source preparation, not a declaration that all native sources or all
  platform builds have been cleared.

Keep dependency-specific copyright notices and exceptions in addition to these
generic license texts. See [the licensing guide](../docs/LICENSING.md) for source
distribution, library replacement, and final-build review instructions.
