# GLS10 hardware qualification on Raspberry Pi

The campaign adapts the local November soak runner from
`build/sonar-boundary-2026-11-23/fd-run-2026-11-25/soak.py`. It starts a fresh
OpenScope engine session for each trial through the existing authenticated
controller API, then drives the loopback viewer API. Keep the GLS10 powered
between automated trials. A new engine negotiation is a new application
session. The GLS10 can reuse a base, so the report counts distinct bases and
records the sample distribution.

The earlier local snapshots are historical evidence. The November 23 full run
reported 172 passing sessions with 1-2 retries on every Disable. These
are expected: the viewer retries each second and the GLS10 takes about 5-8 s
to stop streaming. The summary lists retry counts separately and flags only
a Disable that used all four retries. Subsequent
filtered runs logged initialization timeouts and observed FC, FE and FF.
The FD-targeted run negotiated 110 sessions without seeing FD. Use the raw
prior logs if you need to compare firmware, timing, or a specific event.

## Before lab approval

On the Pi, connect the powered GLS10 and LVS32 according to the lab's bench
procedure. Confirm with staff that prolonged transducer operation and repeated
Enable/Disable cycles are permitted for the setup. Use a dedicated sonar
Ethernet NIC and a different connection for SSH. Identify the NIC with
`ip -br link` and `ip -br address`. OpenScope configures the head end as
`172.16.6.1/16`; the GLS10 uses `172.16.3.0`. Stop any other OpenScope session
and disconnect any competing head unit. Record the Pi model, OS and architecture,
GLS10 firmware, adapter, and whether the GLS10 started warm or cold.

Install the distro's libpcap and OpenCV runtime dependencies, `iproute2`, and
`tmux` if using SSH. Use a working Python with the pinned requirements.
The project source guide uses Python 3.12. Verify wheel availability on the Pi
before the hardware window. Keep at least 1 GiB free for campaign logs and
environment overhead beyond the installed dependencies. Autosave and
recording stay off. Log size depends on firmware and retries. Check actual
usage after stage 1. Optional PCAPs are additional and should be short.

Use a dedicated checkout of the candidate. Obtain its full commit SHA from
the reviewed branch or release tag and set `CANDIDATE` to that SHA. Fetch
the candidate first if it is missing from the Pi. Both runners compare the
supplied SHA with HEAD and reject tracked changes. Keep this SHA fixed for
the campaign. A new candidate needs its own results directory.

```bash
SRC="$HOME/OpenScope-gls10-qualification"
cd "$SRC"
git switch --detach "${CANDIDATE:?Set CANDIDATE to the reviewed full SHA}"
git status -sb
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt pytest
.venv/bin/python -m pytest -q backend/tests
.venv/bin/python tests/hardware/gls10_campaign.py --help
```

Review the test results before launching the hardware run.

## After lab approval

On the Pi, start `tmux new -s gls10` and run the following inside it. Replace
`eth0` if the dedicated interface has another name. Keep the same results
directory, runner, and gap for all four stages.

```bash
SRC="$HOME/OpenScope-gls10-qualification"
RUNNER="$SRC/tests/hardware/gls10_campaign.py"
RESULTS="$SRC/testing_results/pi-${CANDIDATE:?Set the same reviewed SHA}-campaign"
IFACE=eth0
mkdir -p "$RESULTS"
sudo -v
"$SRC/.venv/bin/python" "$RUNNER" --source "$SRC" --commit "$CANDIDATE" --results "$RESULTS" \
  --interface "$IFACE" --stage 1 --hardware-ready
```

Review the stage 1 summary and current disk usage before starting stage 2.
Run subsequent stages individually, substituting `STAGE=3` or `STAGE=4` after
reviewing the preceding stage.

```bash
STAGE=2
sudo -v
"$SRC/.venv/bin/python" "$RUNNER" --source "$SRC" --commit "$CANDIDATE" --results "$RESULTS" \
  --interface "$IFACE" --stage "$STAGE" --hardware-ready
```

| Stage | New sessions | Cumulative | Provisional wall time |
|---|---:|---:|---:|
| 1 · Validate the harness | 10 | 10 | 37–41 min |
| 2 · Preliminary verification | 50 | 60 | 2 h 57 min–3 h 18 min |
| 3 · Stress | 240 | 300 | 14 h 2 min–15 h 42 min |
| 4 · Extended reliability | 200 | 500 | 11 h 42 min–13 h 5 min |

Prior runs logged startup up to about 17 seconds, most zoom confirmations in
about one second, and Disable confirmation in roughly 6–9 seconds. Budget
30–55 seconds per trial for this expanded sweep and cleanup, 180 seconds
between sessions as in the prior campaigns, and a five-minute sustained
stream check at each stage end. The estimates include the sustained check and
exclude stage review time. The 40-second startup wait, 14-second range waits,
23-/35-second Disable/Enable waits and 25-second stop wait can extend individual
trials during a failure. The summary measures the first 10 trial durations and
projects the remaining 490 using that mean plus the gap. The five-minute
hold in stage 1 makes this projection conservative.

The first trial and any FC–FF hit run the complete range set. Other trials
exercise direct changes across banks, `min`, both zoom directions, and a
Disable/Enable pair. Every fifth trial requests 15 ft at startup. Odd slots
try to reach Disable as soon as there are decoded frames and the initial
50900/50224 handshakes are present, so the request may land before 50227 is
ready. Even slots wait for all three initializations. A timeout awaiting a
usable session is a failed trial. The range checks require both the emitted
packet bytes and a device-frame-derived confirmation. Disable requires a
previously live stream, the command log, sustained decoded-frame silence,
no recent image-sized packets, and an active link. Enable requires new
frames. An accepted request alone earns no pass.

Each control channel must initialize exactly once per trial. The one
exception is TCP 50227 during the five-minute hold: on the bench that
connection ended about 30 seconds after each open and OpenScope reopened it,
ten times per hold, without a stalled frame. The trial still passes when the
hold keeps its frames, a Disable and an Enable are confirmed after it, and
cleanup is clean; the summary lists the reopens by trial. Reopens in any other
trial, a second 50900 or 50224 initialization, a stalled frame or a failed
post-hold Disable or Enable fail the trial. The engine log records why each
50227 connection ended (`TCP 50227 connection ended`).

The device chooses the session base. No inspected hardware entry point can
force an individual low byte. All fresh sessions count toward the staged
sample and the runner prioritizes the full sweep on rare hits. The offline
suite supplies deterministic wrap values, captured selector carry/borrow
cases, retry timing, and reconnect coverage. With uniform independent bytes,
FC–FF collectively occur about once in 64 sessions. Even 500 sessions give
only about a 52% chance of seeing all four at least once under that model.
Use the observed histogram rather than assuming coverage. Keep missing
values, successful early dispatch, deliberate dispatch expiry/reconnect,
and any unresolved behavior open as applicable. The automated campaign uses
warm sessions and does not deliberately interrupt power or Ethernet. Arrange
separate staff-approved cold-start and controlled reconnect/expiry trials
if needed to close those cases.

## Monitor, stop, and resume

- Watch `tail -F "$RESULTS/progress.log"` and read `cat "$RESULTS/summary.txt"`.
  The summary updates after each completed trial and during longer checks.
  It includes pass/fail totals, elapsed time, ETA, command counts and
  observed/exercised/passing boundary cases.
- Detach from tmux with **Ctrl+B**, then **D**. Reconnect with
  `tmux attach -t gls10`. An SSH disconnect leaves the tmux process running.
- To stop, reattach and press **Ctrl+C once**, then wait for the stop message.
  The runner requests session stop, checks recovery, shuts down the
  controller, and retains the partial trial and logs. Avoid SIGKILL.
  Follow lab procedure to leave the transducer in the required final state.
- To resume, ensure the old runner and session stopped, refresh `sudo -v`,
  then rerun the same stage command. Interrupted trials stay in the history
  and receive a new trial ID when their campaign slot is retried.
- If network recovery is pending, inspect the connection and stop any
  remaining campaign process before restoring the journal:

```bash
sudo "$SRC/.venv/bin/python" "$SRC/backend/head_unit_emulator.py" \
  --restore-network --network-state "$RESULTS/session-data/network-recovery.json"
ip -br address show dev "$IFACE"
```

## Results and investigation

`events.jsonl` is the staged event history, `checks.csv` contains timestamped
checks and evidence, and `summary.txt` contains the cumulative totals and
open cases. `trial-NNNN.log` and `controller.log` retain the process logs.
`alerts.log` records failures and `progress.log` retains the terminal
output. The result set records observed range command bytes and expected
sonar-state words. For the actual sonar-state bytes, take a dedicated
interface packet capture during an approved targeted reproduction. Start it
in another Pi terminal before reproducing the failure, then stop it with
Ctrl+C after the outcome.

```bash
sudo tcpdump -ni "$IFACE" -s 0 \
  -w "$RESULTS/repro-$(date +%Y%m%d-%H%M%S).pcap" \
  'host 172.16.3.0 and (tcp port 50900 or tcp port 50224 or tcp port 50227 or udp port 50223)'
```

Use TCP stream reassembly to inspect record bytes and check that image
datagrams cease while the control connections remain available.

For each failure, preserve the trial ID, base, command ID, requested and
observed range, stream state, timestamps, adapter state, and trace. Use
`checks.csv` and the trial log to reconstruct initialization, dispatch,
and response in order. If healthy frames continue at the old range after a
correct range write, classify it as an ignored-command candidate. A different
reported range warrants selector-bank and range-estimation checks. Missing
init replies, inactive Ethernet, failed dispatch, and missing harness
evidence require separate investigation. Compare packet words with the
known cases before assigning a software regression. Reproduce on the
same build and setup, then propose a minimal fix and get approval before
editing production code. Keep targeted repros and later builds in distinct
result directories.

A controller/API or cleanup failure, or three consecutive failed trials,
halts the campaign for review. Stop the run immediately if lab staff
identify a hardware safety concern. Keep a dated investigation entry for
each failure or Disable that used all its retries, including classification, repro steps,
root cause evidence, proposed fix and verification. Hand off the summary
with any missing coverage and unresolved issues even if all 500 trials finish.

## Long recording test

After the same hardware approval and setup, use a fresh output folder on a
drive with room for video, echograms and JPEGs. Set `OUT` to that folder.
This test runs for four hours by default, changes range every 20 minutes,
and starts a new clip every five minutes. Use `--no-frames` for a separate
video and echogram run.

```bash
sudo -v
"$SRC/.venv/bin/python" "$SRC/tests/hardware/gls10_long_run.py" \
  --source "$SRC" --commit "$CANDIDATE" --interface "$IFACE" \
  --output "${OUT:?Choose an empty recording directory}" --hardware-ready
```

Keep `summary.txt`, `events.jsonl`, `samples.csv` and the controller log.
A passing run requires clean shutdown and network restoration, zero engine
errors or tracebacks, no stalls over five seconds, confirmation of all
requested ranges, and nonempty video, echogram and requested JPEG output.
Check the number of range requests and clips against the intended schedule.
Inspect a frame from each clip with the [offline converter](../../backend/README.md#offline-conversion).
A short run without a scheduled range change provides no range evidence.

## Unattended overnight run (KA3005P bench)

`gls10_overnight.sh` chains the interruption runner (every automatic
scenario, twice), qualification stages 1 and 2, and the long recording run
into one command of about ten hours. Results go to
`testing_results/overnight-<date>/`, with `overnight.log` listing each phase,
its exit code and, at the end, every summary. A failed phase does not stop
the later ones; stage 2 needs a complete stage 1. Before the campaign and
the long run, a one-trial interruption run enables sonar if the GLS10 kept
it off, since those runners need it transmitting from the start.

```bash
sudo -v
"$SRC/tests/hardware/gls10_overnight.sh"
```

It needs `SRC` and `CANDIDATE` set and the `dialout` group; `IFACE`
(default `eno2`) and `LONG_HOURS` (default 4) are optional. Press Ctrl+C once
to stop: the current runner shuts down cleanly and no later phase starts.
