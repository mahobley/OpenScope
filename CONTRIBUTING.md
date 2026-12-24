# Contributing

Open an issue before substantial changes. Include your OS/architecture and
hardware setup when reporting sonar behavior. Keep pull requests focused and
include a description of the behavior changed and relevant validation.
Contributions to this project are submitted under its MIT License; third-party
code must retain its original license and attribution. Dependency changes must
update THIRD_PARTY_NOTICES.md, the licensing reference/source manifests, and
applicable corresponding-source requirements in docs/LICENSING.md.

Use Python 3.12 and Node.js 22.12+. From the repository root:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt pytest
.venv/bin/python -m pytest -q backend/tests
cd desktop
npm ci
npm test
SONAR_PYTHON="$(pwd)/../.venv/bin/python" npm run smoke:backend
```

On Windows use `.venv\Scripts\python.exe` and PowerShell environment syntax.
Source tests do not require sonar hardware. Hardware validation must separately
check live viewing, range and enable/disable controls, recording, shutdown,
and network cleanup. Never claim support for a platform based on mocks alone.

## Release archives and bundled licences

Everything published with a release, inside an app or beside it, is read by
people outside the project. Keep to these rules whenever you change packaging,
a build script or a dependency. The licensing guide explains each one under
["What the archives hold"](docs/LICENSING.md#what-the-archives-hold) and
["Notices the build adds"](docs/LICENSING.md#notices-the-build-adds).

- **Write every release archive through `scripts/release_archive.py`.** Name
  what goes in. Do not sweep in a whole folder such as `docs/` or `build/`, and
  do not assemble or edit an archive by hand.
- **Publish nothing about the build machine or the build's by-products:** no
  checkout or home folder paths, bytecode, caches, logs, or Finder and editor
  files. The archive writer and the packaged-notice check reject these. If one
  of them stops a build, remove the cause; do not loosen the check.
- **Keep each platform's archive and app to that platform.** A file under
  `scripts/` or `third_party/` that only some platforms use has `macos`,
  `windows`, `linux` or `conda` in its path, and is left out of the others.
- **Ship the full licence text of every bundled component,** including code
  that is compiled into another library. Where a component's own package
  leaves a text out, add the unmodified upstream text under
  `third_party/notices/`, record where it came from in
  `third_party/license-origins.json`, and list it in
  `third_party/notice-supplements.json`.
- **Put the exact source of GPL, LGPL and MPL code in the platform's source
  archive.** Sources that the native build recipes do not already retain are
  listed, with a pinned digest, in `third_party/release-sources.json`.
- **State versions once and let the build check them.** The FFmpeg and Qt
  versions in `THIRD_PARTY_NOTICES.md` and the versions in the two manifests
  above are compared with what was built. When a build stops on one, confirm
  the new version's terms and update the entry; do not copy the old text
  forward.
- **Add a test with each new rule,** in `backend/tests/test_release_archive.py`,
  `backend/tests/test_notice_supplements.py` or
  `desktop/test/license-files.test.js`.

Follow existing Python/JavaScript conventions. Avoid including logs, captures,
recordings, credentials, local environments, or generated build outputs in PRs.
Report security issues privately as described in SECURITY.md.
