# Release validation

## 0.2.0 release packages — 2026-12-24

The published packages were built from a clean checkout of
`5307eef37e4809c48690f63d3d5d77b7b777b1bd`, the commit tagged `v0.2.0`. The
checks workflow passed on that commit on Ubuntu, macOS 15 and Windows 2022:
the Python suite, the desktop suite and the source backend smoke check.

| Package | Built on | Build | SHA-256 |
| --- | --- | --- | --- |
| `OpenScope-0.2.0-arm64.dmg` | macOS 15.6.1, Apple Silicon, Node 26.8.2 | `551977340958` | `571c8c43f4329f6c4df43d2fff43fa0450449c5954babec1c3391c6d4cabac8b` |
| `OpenScope Setup 0.2.0.exe` | Windows 11 x64, Node 24.19.0 | `e4e3b562c87d` | `ec0e5ce88bb140bf339148e37c538cfa5af0694a19a26f66b1f0536d5a151815` |
| `OpenScope-0.2.0.AppImage` | Ubuntu 24.04.5 x64, Node 22.22.3 | `551977340958` | `3df5f79bf093421df1ed6e83332514584364f8ba61c7818da06280593c26267a` |
| `OpenScope_0.2.0_amd64.deb` | same build as the AppImage | `551977340958` | `222d518acc4cdaad99d516dd927bd99bfde71129e80c5457d1c477ee21b459f4` |

Every package bundles Python 3.12.15 and Electron 44.7.2. GitHub lists the
Windows installer as `OpenScope.Setup.0.2.0.exe`. The build identifier is a
digest of the application source as it sits on the build machine, so the
Windows value differs from the other two for the same commit.

On the machine that built it, each package passed:

- a clean `npm ci`;
- the media check that the backend build runs (FFV1 AVI/MKV, H.264
  MP4/M4V, JPEG and PNG);
- the packaged lifecycle smoke check, which on macOS is part of the package
  verification that `npm run build:mac` ends with;
- the strict native notice check, with no entry left to review;
- on Linux and Windows, the desktop suite: 79 passed on Linux; 76 passed
  and 3 skipped on Windows.

Each source archive names the commit above and none is marked as made from
uncommitted files. The checkouts were still clean after the builds.

| Source archive | SHA-256 |
| --- | --- |
| `OpenScope-0.2.0-mac-arm64-third-party-sources.zip` | `f5d8c951a6466d53f0280f4a7f90555fb750da33acb5bf559b3b4c9ab8ac625b` |
| `OpenScope-0.2.0-win-x64-third-party-sources.zip` | `2cdf94684973bf2ed47cf90971f1dd0f50b4d2a3920076f309f39d42a4fa5bf5` |
| `OpenScope-0.2.0-linux-x64-third-party-sources.zip` | `dd995326b0d849e4ae11e799631e2bfcb4ac9601ade4cab6991ae920e50d41b1` |

The maintainer reports that the packaged-app checks in section 6 of the
[release checklist](RELEASE_TODO.md) passed with a GLS10 on these packages
on all three platforms. The results of the individual checks were not
written down, and no logs from those sessions were reviewed for this record.

Not covered:

- The desktop suite was not run again on the Mac for this build. It passed
  there before the merge (79 tests).

## 0.2.0 candidate qualification — 2026-12-22 and 23

### GLS10 bench run

An unattended run of `tests/hardware/gls10_overnight.sh` on Linux x86_64
(Ubuntu 24.04) from source at `feb5f51e113560ebaaaaa000d0a473197fdd14c0`,
20:31 to 05:31. Every phase exited 0.

- **Interruptions:** 42 trials, 40 passed. Both flagged trials were the
  10-second Ethernet link-down case. Every functional check in them passed:
  the stream recovered in 6.5 s, the range was kept, and Disable and Enable
  were confirmed. They were flagged because the engine log held a
  traceback, which is zeroconf logging a handled "Network is unreachable"
  from its mDNS socket while the link was down. Blackouts and power blips of
  0.5 to 30 s, a 2-second link-down, cold starts, and cuts during a range
  change, a Disable and a recording all passed twice.
- **Control campaign, stages 1 and 2:** 60 fresh sessions, 60 passed, and
  582 of 582 range changes confirmed. Disable took one retry in 53 sessions
  and two in 7. TCP 50227 reopened nine times in each five-minute hold
  (trials 10 and 60), which the runner accepts there.
- **Session low bytes:** 56 distinct values in 60 sessions. Of the boundary
  values the runner tracks it saw `CA`, `F4`, `FA` (twice), `FC`, `FD` and
  `FF` (twice), and exercised the range +2, range +4, range ID, sonar +1
  and sonar +12 wraps. The GLS10 did not offer `CB`, `F3`, `FB` or `FE`;
  those have no passing session.
- **Four-hour recording:** 240 of 240 minutes with no stream stall over
  5 s, 11 of 11 range changes confirmed, and 47 five-minute rollovers of
  both the sonar recording and the echogram. It saved 206,109 JPEG frames
  (11.48 GB), 48 MP4 files (7.00 GB) and 48 PNG files to the internal disk,
  not to a USB drive. The engine exited 0 and cleanup was clean.
- **Conversion:** the offline converter wrote a 900-by-900 fan image from
  the middle frame of each of the 48 clip folders. They have not been
  inspected by eye.

The bench run was not repeated on the later commits: the app icon, and the
changes of 2026-12-23 listed in the [changelog](../CHANGELOG.md) (the
Windows session stop, the recording timer, the startup banners and
messages, and the loopback server startup).

### Automated checks

With all of those changes, on the pinned requirements:

| Platform | Python suite | Desktop suite |
| --- | --- | --- |
| macOS 15.6.1, Apple Silicon, Python 3.12.9, Node 26 | 299 passed, 1 skipped | 54 passed |
| Windows 11 x64, Python 3.12.10, Node 24 | 298 passed, 2 skipped | 51 passed, 3 skipped, before the loopback server change |

The suites were not run on Linux outside the checks workflow. Before these
changes the workflow passed on Ubuntu and Windows and failed on macOS at
`0917357`: the controller did not report ready within 10 s because binding
its HTTP server waited on a reverse DNS lookup of `127.0.0.1`. The loopback
server change removes that lookup. Its effect on the macOS runner is known
only once the workflow has run on it.

### Candidate packages and hardware checks

These packages were built for checking. The release packages are built from
the merge commit and need their own packaged checks.

| Package | Build | Source |
| --- | --- | --- |
| macOS Apple Silicon DMG | `6f12a964b3e7` | `0917357` |
| Linux x64 AppImage and DEB | `6f12a964b3e7` | same application source as `0917357` |
| Windows x64 installer | `cc43566cf7a4` | `0917357` |
| Windows x64 installer | `8ec3213e5390` | plus the session stop fix |
| Windows x64 installer | `0d503c415329` | plus the timer, banner and message changes |
| macOS Apple Silicon DMG | `fc3589206c8a` | same changes as the last Windows build |

Each passed the packaged lifecycle smoke check on the machine that built it.
Each also passed the strict native notice check, except Windows
`8ec3213e5390`, on which it was not run. The first macOS build passed the
frozen media check as well (FFV1 AVI/MKV, H.264 MP4/M4V, JPEG and PNG).

On 2026-12-23 the maintainer ran the packaged-app checks with a GLS10 on
the Mac, Windows 11 and Ubuntu 24.04 machines and reported that they passed
on all three. The results of the individual checks were not written down.
What the Windows logs show for those sessions:

- On `cc43566cf7a4`, a confirmed Disable and Enable, range changes to 65
  and 35 ft, and 30-second autosave segments. Quitting left
  `SonarHeadUnitViewer.exe` running, and installing again over it left the
  backend folder empty. That is the fault the session stop fix addresses.
- On `8ec3213e5390`, no backend process remained after quitting and the
  engine logged its own "Stopping" line. Range changes to 20, 25, 30,
  minimum, 80 and 120 ft were sent, and a Disable and an Enable completed.
- On `0d503c415329` the maintainer reported that the checks passed with the
  GLS10, including the page changes. Its logs were not reviewed.
- A 62-frame clip folder recorded by the Windows package converted with the
  offline converter: 62 fan images and a contact sheet.

Not covered:

- No macOS or Linux package containing the 2026-12-23 changes has been run
  with a sonar. Sessions on those platforms are stopped as before.
- Installing 0.2.0 over a 0.1.0 that has run since the last restart was not
  tried. [Known issues](KNOWN_ISSUES.md#updating) tells Windows users to
  restart first.
- Whether a recording still running when the Windows app quits is finalized
  was not confirmed from the logs.

## 0.2.0 recording migration with real recordings — 2026-12-22

Checked on Linux x86_64 with the pinned backend requirements.

- 21 frames from five field recordings made with 0.1.0, at 15, 40 and 100 ft,
  each a `*_raw_rotated.png` with its `*_theta.csv`. The 0.2.0 converter and
  the converter from the `v0.1.0` tag wrote pixel-identical 900-by-900 fan
  PNGs for every frame, in both the orange and gray colour schemes (42
  pairs). Directory mode with `--metadata-dir` also converted all 21.
- Eight JPEG frames sampled across one five-minute clip of the four-hour
  bench recording made with commit `fd85912`. The converter read the embedded
  angle table from each and wrote a fan image and a contact sheet; the fans
  were inspected by eye. The frame format has not changed since that commit.

Frames recorded by the candidate were converted on 2026-12-23; see the
qualification record above.

## 0.2.0 source candidate — 2026-12-21

Local checks on macOS Apple Silicon used Python 3.12 and the pinned backend
requirements. The backend passed 245 tests with one Windows-only skip.
All 52 desktop tests passed on Node 26 with the lockfile dependencies.
The backend lifecycle smoke check passed authenticated startup, preferences,
restart and shutdown.

The 0.1.0 writer produced a synthetic 511-by-512 recording with the original
PNG, text summary and angle CSV. The new converter discovered those files
automatically and produced a byte-identical 900-by-900 fan PNG compared
with the 0.1.0 converter in the same environment. Tests also cover mixed
folders, external metadata, damaged frames and queued retry expiry.

The previous package results below apply to 0.1.0. Windows and Linux CI,
packaged builds, real recordings and live GLS10 checks remain outstanding
for 0.2.0. Record the full candidate SHA and the observed base bytes for
the [hardware campaign](../tests/hardware/README.md). Low-byte wrapping
for state words at `0xf4–0xff` and additional range words at `0xfc–0xff`
remains unverified on hardware for this candidate.

## Packaged hardware testing — 2026-10-15

The maintainer confirms all offered packages have now been tested with sonar
hardware: macOS Apple Silicon DMG, Windows x64 EXE, and Linux x64 DEB/AppImage.
The known sonar-disable and range-control issues remain. Installers are unsigned
and request administrator rights for networking. See [RELEASE_STATUS.md](RELEASE_STATUS.md)
for automated build checks. The records below describe earlier preparation stages.


## Packet adapter migration — 2026-10-14, Linux x86_64

- Replaced application Scapy imports with the libpcap/Npcap adapter and dpkt 1.9.8.
- Python source suite: 206 passed, 1 platform-specific skip, 22 existing Pillow
  deprecation warnings, using the pinned runtime dependencies on Python 3.12.
- All six desktop JavaScript test files passed.
- Source controller smoke check passed: authenticated API, persistent settings,
  restart, and clean shutdown.
- New packet tests cover Ethernet/ARP wire bytes, IPv4/IPv6 UDP extraction,
  capture timestamps, mDNS questions/SRV records and checksums, malformed and
  fragmented packets, adapter metadata, cancellation, and capture/send failures.
  A saved Ethernet capture was read through real libpcap without capture privileges.
- Linux native interface enumeration succeeded. The frozen three-executable
  backend built, and the frozen controller passed the lifecycle smoke check.
  Its Python archives include dpkt and the adapter and contain no Scapy modules.
  All three frozen executables passed `--help`; the frozen controller's
  authenticated interface API enumerated the host's two eligible Ethernet adapters.
- A fresh license inventory includes dpkt's license and the installed Linux
  libpcap distribution's copyright notices, with no Scapy package entry.

No live packet capture/transmission or sonar hardware session was performed.
macOS/Windows adapter behavior and installer builds have not been tested for
this migration. Earlier hardware results and pre-existing installers do not
qualify the replacement packet adapter. Rebuild installers and qualify each
offered platform before release. The remaining native-library
review remains a separate release task. npm/Python dependency
audit results are now recorded in [DEPENDENCY_AUDIT.md](DEPENDENCY_AUDIT.md).

## Earlier preparation record — Apple Silicon

Validated on 2026-10-14 in the separate release checkout on an Apple Silicon Mac.

- Python source suite: 158 tests passed (22 Pillow deprecation warnings).
- Desktop JavaScript suite: 20 tests passed.
- Source backend smoke check: startup, authenticated API, persistent settings,
  restart, and shutdown passed without sonar hardware.
- Python dependency license collection: completed successfully.
- Documentation links and shell syntax: checked.

An initial Python run failed 14 recording tests while less than 256 MiB was
free; that exercised the existing low-disk guard. The suite passed after removal
of disposable files created by this preparation.

The attempted Mac build exposed and corrected a license-metadata collection
error. Full installer rebuilding and package verification remain pending because
there is insufficient free disk space. Build entry points now require at least
3 GiB before creating a backend environment. This branch contains no newly
qualified installer artifacts.

Windows and Linux installer builds have not been executed locally. The manual
CI packaging workflow is provided but has not been run. Hardware controls and
clean-machine installation were not retested during this preparation. Existing
reported testing is limited to Apple Silicon MacBooks and Linux; known sonar
disable and range-control issues remain.

The earlier npm install reported 11 audit findings (9 moderate, 2 high); this is
superseded by [the dependency audit and fixes](DEPENDENCY_AUDIT.md). Dependency
license/source obligations and platform signing likewise remain release checks.
