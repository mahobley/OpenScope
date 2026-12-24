# Changelog

## 0.2.0 — release candidate

**Breaking recording change.** Tools that expect rotated PNGs and separate
metadata must adapt to unrotated JPEGs with embedded metadata. The
[offline converter](backend/README.md#offline-conversion) reads both formats
and can look up historical sidecars in another directory.

- Bound queued sonar retries to the original confirmation deadline so a
  reconnect cannot dispatch a stale retry after that deadline.
- Validate embedded JPEG checksums during offline conversion and report
  individual failures while continuing through mixed recording folders.

- Reconnect sooner after the GLS10 loses power. On Linux a control
  connection now fails once the GLS10 has left its data unacknowledged for
  10 s, instead of waiting for TCP retransmission backoff; bench recovery
  after a power cut took 28 to 112 s and depended on the cut length.
  After losing a session, the engine waits for the GLS10 to answer UDP
  50051 discovery before opening the next TCP 50224 session; reconnecting
  without it left TCP 50227 refused and no images.
  A rebooted GLS10 only comes online about 15 s after it next sees the
  head unit's UDP 50030 presence record, which the consolidated profile
  sends every 30 s. After losing the GLS10 (session lost, or on Linux the
  Ethernet link returning) OpenScope now sends it every second until the
  GLS10 answers.
  When a new GLS10 control session starts while a TCP 50227 connection
  from before it is still open or still starting (a comms gap of about
  10 s), reopen it; a carried-over 50227 connection left Enable and Disable
  unsendable.
- When the GLS10 is connected but sends no images, say so, explain that its
  sonar is probably off, and offer Enable sonar. The GLS10 keeps sonar
  disabled across sessions, and the previous message pointed at power and
  Ethernet instead.
- Restore the user's last Enable or Disable after the GLS10 loses power or
  reconnects. The GLS10 saves its sonar state with a delay, so a power cut
  soon after a toggle brought it back in the old state. Nothing is sent if
  the user never toggled the sonar, so a new session never auto-enables it.
  A newer Enable or Disable always replaces a restore still waiting to go out.
  If the GLS10 restarts streaming before a restored Disable reaches it, the
  viewer waits for that Disable, with the restore's own 60-second allowance,
  instead of reporting sonar as enabled over a stream that then stops.
  The viewer also looks for that Disable before it retries or gives up on
  one of its own sent just before the reconnect, and asks the engine again
  when the answer is lost instead of treating silence as "no restore".
  The engine resends a request for the viewer only while the send the
  viewer was watching is still the newest, so a retry of an earlier send
  cannot replace a restore that went out in the meantime.
  A Disable the GLS10 ignored, one that could not be sent, and one after
  which the stream resumed by itself are no longer restored at the next
  reconnect: the viewer shows sonar enabled in those cases, and a replayed
  Disable would stop that stream. A restore can no longer replace an Enable
  or Disable requested while it was being queued.
- Restore the user's range after the GLS10 loses power or reconnects. A
  power-cycled GLS10 restarts at a range it stored earlier, not necessarily
  the latest one, while OpenScope kept showing the range the user had chosen;
  each new GLS10 session is now sent the most recently requested range.
- Fix range changes being ignored for a whole session when the range command
  ID carried past the session base's low byte (about one session in five).
- Start the sonar enable/disable retry and confirmation timers only once the
  command has actually been sent to the GLS10. Previously a request made before
  the control channels were ready triggered repeated Disable writes. A request
  that cannot be sent within 15 seconds now shows a warning.
- Record sonar frames as the GLS10's own JPEG, byte for byte, in place of a PNG
  of the decoded image. Each `frame_NNNNNN.jpg` carries its metadata inside the
  file: capture time, temperature, tilt, roll, requested range and the sonar's
  range and beam-angle data, protected by checksums. The separate
  `_warp_metadata.txt` and `_theta.csv` files are no longer written, so a
  recording has one file per frame instead of three. The image is no longer
  rotated. See "Recorded frame files" in `backend/README.md`.
- Save recorded frames in a separate folder for each recording clip, inside
  the frames folder and named like the clip's video (`frames_…/sonar_…/`,
  `frames_…/sonar_…_002/`, …), instead of one folder for the whole session.
  Each clip folder is new, including after output paths are reapplied or the
  viewer restarts with the same paths.
  On exFAT drives a single large folder slowed frame saving from about 17 to
  2 frames per second over a four-hour recording.
- Change the default autosave segment length from 10 to 5 minutes.
- On Windows, close the viewer and finalize its recordings when a session
  stops or OpenScope quits. Every stop used to leave
  `SonarHeadUnitViewer.exe` running. It held files in the install folder,
  and installing over it left the app unable to start. Read
  [Updating](docs/KNOWN_ISSUES.md#updating) before replacing 0.1.0.
- Show whole seconds on the recording timer. While a recording is split
  into clips it shows the time in the current clip, the clip number used
  in its file name, and the total recording time.
- Show the "Sonar disabled" banners when a session starts with the GLS10
  connected and its sonar off. The Enable sonar button stands alone.
- Explain a cancelled administrator request on the startup screen, in
  place of the launcher's raw error.
- Label echogram outputs "echogram" where the page said "echogram PNG".
- Start the controller and viewer without a reverse DNS lookup of the
  loopback address. On macOS a slow resolver delayed startup by seconds.
- Fetch zlib for the macOS runtime from its GitHub release and link FFmpeg
  with room for rewritten library paths. Each had stopped a build on a
  machine without cached sources.

## 0.1.0 — beta

- Desktop sonar viewer for GLS10 with an LVS32 transducer, with live sonar,
  echogram, display controls, and video/PNG recording.
- Tested packaged apps on macOS Apple Silicon (DMG), Windows x64 (EXE), and
  Linux x64 (DEB and AppImage), including sonar hardware operation.
- Local authenticated controller startup, diagnostics export, persistent
  settings, and recording destinations.
- libpcap/Npcap packet adapter with dpkt, plus network recovery on macOS and Linux.
- Updated bundled runtimes, dependency notices, and native build recipes.

### Installation and permissions

The installers are unsigned. macOS and Windows may show security warnings;
macOS builds are not notarized. OpenScope requests administrator rights for
sonar networking, including adapter configuration and packet capture/send.
On macOS and Linux, only the backend is elevated; Windows requests administrator
execution for the application. Linux requires polkit and a desktop authentication
agent. Windows requires a separate Npcap installation.

### Known limitations

- Disabling sonar sometimes does not work; confirm the device response.
- Range control sometimes requires restarting the app or sonar setup.
- Intel Macs, exact minimum OS versions, and broader hardware/firmware
  compatibility have not been established.

See [installation instructions](docs/QUICK_START.md) and
[known issues and troubleshooting](docs/KNOWN_ISSUES.md).
