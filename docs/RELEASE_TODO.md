# OpenScope 0.2.0 candidate checklist

Use the [release procedure](RELEASING.md) and [validation record](VALIDATION.md)
alongside this list. Published 0.1.0 packages have separate test evidence.

## 1. Qualify the candidate on the Raspberry Pi

- [x] Record the full candidate SHA. Run the [control campaign and long
      recording test](../tests/hardware/README.md) with the same `--commit`.
      Run on `feb5f51e113560ebaaaaa000d0a473197fdd14c0`; see the
      [validation record](VALIDATION.md).
- [x] Record session low-byte coverage for sonar state (`0xf4–0xff`) and
      range offsets 12 and 24 (`0xfc–0xff`). Document any gaps.
- [ ] Check five-minute rollover, repeated frame IDs, USB drive performance,
      and confirmation after a dropped control connection. The overnight run
      covers rollover and dropped connections. It recorded to the internal
      disk.

## 2. Version and recording migration

- [x] Set desktop and lockfile versions to 0.2.0 and use that version in
      source and notice archive names.
- [x] Describe the breaking recording change in the changelog.
- [x] Compare a real 0.1.0 recording with its historical fan output and
      inspect a new JPEG and its conversion. See the
      [validation record](VALIDATION.md).

## 3. Documentation

- [x] Update quick start, known issues and hardware instructions.
- [ ] Add final platform, hardware and installer evidence to the release records.

## 4. Check the final candidate on macOS, Windows and Linux

- [x] Confirm the three CI jobs pass on the commit intended for merge.
- [x] Python suite: `python -m pytest -q` in `backend/`.
- [x] Desktop suite: `npm test` in `desktop/`.
- [x] Source backend smoke check: `npm run smoke:backend` in `desktop/`.

Windows deserves the most attention. The new frame writer and the per-clip
folders use the same write-to-temporary-then-rename code that needed
Windows-only fixes for 0.1.0.

## 5. Build each platform

- [x] macOS Apple Silicon: `npm run build:mac`.
- [x] Windows x64: `npm run build:win`.
- [x] Linux x64: `npm run build:linux` for the AppImage, plus the DEB command
      in [BUILD.md](BUILD.md).
- [x] Run the packaged smoke check on each build.
- [x] Run `node scripts/verify-licenses.js /path/to/resources --strict-native`
      from `desktop/` on each build.
- [x] Regenerate the third-party source and notice ZIPs. The licence review
      was repeated for 0.2.0; see [release status](RELEASE_STATUS.md).

## 6. Check each packaged app with the sonar

- [ ] Connect and view live sonar and the echogram.
- [ ] Change range in several fresh sessions. The original fault affected about
      one session in five, so a single session proves little.
- [ ] Enable and disable the sonar, and confirm the device actually stops.
- [ ] Record in each format (video only, JPEG frames only, both) to an exFAT
      external drive, then stop and confirm the files are finalized.
- [ ] Open a recorded frame in an ordinary image viewer.
- [ ] Convert a recorded frame folder with
      `backend/live_viewer/warp_polar_to_xy.py`.

## 7. Release

- [x] Open a pull request to `main` and merge it.
- [x] Tag the release commit.
- [x] Create a draft GitHub release with the installers and the third-party
      source archives.
- [x] State the recording format change prominently in the release notes.
- [x] Repeat the Windows [update guidance](KNOWN_ISSUES.md#updating) in the
      release notes: close OpenScope first, and restart before replacing 0.1.0.

## Testing with saved recordings

The [offline converter](../backend/README.md#offline-conversion) supports
historical angle sidecars and embedded metadata. It exercises image decoding
and geometry. Live control and network setup require the hardware checks above.
