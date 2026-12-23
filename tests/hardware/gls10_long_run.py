"""Hold one long GLS10 session with autosave on, changing range on a schedule.

Starts a single OpenScope engine session through the controller API, records
raw video, echogram and frames to the chosen folder, and requests a new range
every --range-minutes. It logs stream stalls, range confirmations, autosave
progress and TCP 50227 re-initializations, then writes summary.txt.
"""
import argparse
import collections
import csv
import json
import math
from pathlib import Path
import queue
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

RANGE_CYCLE = (50, 20, 80, 10, 100, 35, 150, 7, 200, "min", 60, 15)
STALL_SECONDS = 5
TOKEN = secrets.token_urlsafe()
HTTP = build_opener(ProxyHandler({}))
READY = queue.Queue(maxsize=1)
STOP = threading.Event()
LOG_LOCK = threading.Lock()
INIT_50227 = []  # monotonic times of each TCP 50227 initialization
COUNTS = collections.Counter()


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def note(message):
    line = f"{stamp()} {message}"
    with LOG_LOCK, (OUT / "progress.log").open("a") as stream:
        print(line, file=stream)
    print(line, flush=True)


def event(kind, **details):
    with LOG_LOCK, (OUT / "events.jsonl").open("a") as stream:
        stream.write(json.dumps({"time": stamp(), "event": kind, **details}) + "\n")


def api(base, route, data=None, timeout=4):
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    request = Request(base + route, headers=headers,
                      data=None if data is None else json.dumps(data).encode())
    try:
        with HTTP.open(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"{route} HTTP {error.code}: {error.read(400).decode(errors='replace')}") from error


def capture(proc):
    with (OUT / "controller.log").open("a", buffering=1) as log:
        for line in proc.stdout:
            if line.startswith("SONAR_CONTROLLER_READY "):
                READY.put(json.loads(line.split(" ", 1)[1])["port"])
            if "TCP 50227 initialization response" in line:
                INIT_50227.append(time.monotonic())
            for key, text in (("range_retries", "still pending; retrying"),
                              ("tracebacks", "Traceback"),
                              ("unreachable", "Network is unreachable")):
                if text in line:
                    COUNTS[key] += 1
            log.write(f"{stamp()} {line.replace(TOKEN, '[redacted]')}")


def recorded_files(root):
    sizes, counts = collections.Counter(), collections.Counter()
    for path in root.rglob("*"):
        try:
            if path.is_file():
                kind = ".inprogress" if ".inprogress." in path.name else path.suffix.lower() or "(none)"
                counts[kind] += 1
                sizes[kind] += path.stat().st_size
        except OSError:
            pass
    return counts, sizes


def run_failures(*, ranges, stalls, sizes, save_frames, exit_code, tracebacks, recording_error):
    failures = []
    if stalls:
        failures.append("stream stalled")
    if any(row["outcome"] != "pass" for row in ranges):
        failures.append("unconfirmed range change")
    if exit_code != 0 or tracebacks:
        failures.append("engine error")
    if recording_error:
        failures.append(str(recording_error))
    if not any(sizes[ext] for ext in (".mp4", ".avi", ".mkv", ".m4v")):
        failures.append("missing video")
    if not sizes[".png"]:
        failures.append("missing echogram")
    if save_frames and not sizes[".jpg"]:
        failures.append("missing JPEG frames")
    return failures


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="OpenScope checkout to run")
    parser.add_argument("--commit", required=True, help="full Git SHA of the candidate under test")
    parser.add_argument("--output", type=Path, required=True, help="folder for recordings and logs")
    parser.add_argument("--interface", required=True)
    parser.add_argument("--hours", type=float, default=4)
    parser.add_argument("--range-minutes", type=float, default=20)
    parser.add_argument("--autosave-minutes", type=float, default=5)
    parser.add_argument("--no-frames", action="store_true", help="do not save per-frame JPEGs")
    parser.add_argument("--hardware-ready", action="store_true")
    args = parser.parse_args()
    if not args.hardware_ready:
        parser.error("Physical testing requires --hardware-ready")
    if not all(math.isfinite(x) and x > 0 for x in (args.hours, args.range_minutes, args.autosave_minutes)):
        parser.error("Run duration and intervals must be finite and positive")
    root = args.source.resolve()
    git = ["git", "-C", str(root)]
    commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    if commit != args.commit or subprocess.check_output([*git, "status", "--porcelain", "--untracked-files=no"]):
        parser.error(f"Use a clean checkout of {args.commit}; found {commit}")
    OUT = args.output.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    recordings = OUT / "recordings"
    if any(OUT.iterdir()):
        parser.error("Use an empty output directory for each run")
    recordings.mkdir()
    event("run_start", commit=commit, hours=args.hours, range_minutes=args.range_minutes,
          autosave_minutes=args.autosave_minutes, save_frames=not args.no_frames,
          interface=args.interface)
    note(f"long run starting: {args.hours:g} h, range change every {args.range_minutes:g} min, "
         f"autosave every {args.autosave_minutes:g} min, commit {commit[:7]}")

    controller = subprocess.Popen(
        ["sudo", "-n", sys.executable, "-u", "backend/browser_controller.py",
         "--port", "0", "--viewer-port", "0", f"--auth-token={TOKEN}",
         "--recordings-root", str(recordings)],
        cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        stdin=subprocess.DEVNULL, process_group=0)
    threading.Thread(target=capture, args=(controller,), daemon=True).start()

    origin = viewer = None
    started = time.monotonic()
    status = "completed"
    stalls, ranges, poll_errors = [], [], 0
    last = {}
    pending = None
    try:
        origin = f"http://127.0.0.1:{READY.get(timeout=20)}"
        api(origin, "/api/session/start", dict(
            interface=args.interface, save_root=str(recordings), startup_range="15",
            autosave_raw=True, autosave_echogram=True, save_frames=not args.no_frames,
            autosave_minutes=args.autosave_minutes, auto_configure_interface=True, debug=False))

        def controller_state():
            state = api(origin, "/api/status")
            if not state["running"]:
                raise RuntimeError("engine stopped: " + str(state.get("error") or state.get("message")))
            return state

        until = time.monotonic() + 60
        while not STOP.is_set():
            state = controller_state()
            if state.get("viewer_ready"):
                viewer = state["viewer_url"].rstrip("/")
                try:
                    last = api(viewer, "/api/status")
                except OSError:
                    last = {}
                if last.get("streaming") and last.get("frame_id") is not None:
                    break
            if time.monotonic() > until:
                raise RuntimeError("no image stream within 60 s of session start")
            STOP.wait(.5)
        note(f"stream up after {time.monotonic() - started:.1f} s; range {last.get('range')}")
        event("stream_up", range=last.get("range"), seconds=round(time.monotonic() - started, 1))

        hold_start = time.monotonic()
        end = hold_start + args.hours * 3600
        next_range = hold_start + args.range_minutes * 60
        next_sample = hold_start + 60
        range_index = 0
        frame_id, frame_at = last.get("frame_id"), time.monotonic()
        frames_changed = 0
        stall_from = None

        with (OUT / "samples.csv").open("a", newline="") as samples:
            writer = csv.writer(samples)
            writer.writerow(("time", "elapsed_min", "streaming", "range", "frame_changes_last_min",
                             "image_packets_per_second", "raw_clips", "echogram_clips", "recording",
                             "tcp50227_inits", "stalls", "free_gb"))
            while not STOP.is_set() and time.monotonic() < end:
                now = time.monotonic()
                try:
                    view = api(viewer, "/api/status")
                except (OSError, RuntimeError, ValueError):
                    poll_errors += 1
                    view = {}
                    controller_state()
                if stall_from is None and now - frame_at > STALL_SECONDS:
                    stall_from = frame_at
                    note(f"STALL: no new frame for {STALL_SECONDS} s")
                    event("stall_start", streaming=view.get("streaming"), notice=view.get("notice"),
                          seconds_since_50227_init=round(now - INIT_50227[-1], 1) if INIT_50227 else None)
                if view:
                    last = view
                    if view.get("recording_error"):
                        raise RuntimeError(view["recording_error"])
                    if view.get("frame_id") is not None and view["frame_id"] != frame_id:
                        frame_id, frame_at = view.get("frame_id"), now
                        frames_changed += 1
                        if stall_from is not None:
                            length = round(now - stall_from, 1)
                            stalls.append(length)
                            note(f"stream resumed after {length} s without a new frame")
                            event("stall_end", seconds=length)
                            stall_from = None

                    if pending:
                        target, asked, previous, since_init = pending
                        notice = view.get("notice") or ""
                        outcome = None
                        if (not view.get("range_pending") and view.get("range") == target
                                and notice == f"GLS10 confirmed range: {target} ft"):
                            outcome = "pass"
                        elif view.get("range_change_failed") and f"requested {target} ft," in notice:
                            outcome = "fail"
                        elif now - asked > 20:
                            outcome = "timeout"
                        if outcome:
                            row = dict(target=target, previous=previous, outcome=outcome,
                                       seconds=round(now - asked, 2), notice=notice,
                                       seconds_since_50227_init=since_init,
                                       elapsed_min=round((asked - hold_start) / 60, 1))
                            ranges.append(row)
                            event("range_change", **row)
                            note(f"range {previous} -> {target}: {outcome} in {row['seconds']} s")
                            pending = None

                if pending is None and now >= next_range and view.get("streaming"):
                    target = RANGE_CYCLE[range_index % len(RANGE_CYCLE)]
                    range_index += 1
                    next_range += args.range_minutes * 60
                    if view.get("range") != target:
                        since_init = round(now - INIT_50227[-1], 1) if INIT_50227 else None
                        try:
                            api(viewer, "/api/action", {"type": "set_range", "value": target})
                            pending = (target, now, view.get("range"), since_init)
                        except (OSError, RuntimeError) as exc:
                            ranges.append(dict(target=target, previous=view.get("range"),
                                               outcome="request_error", notice=str(exc)))
                            event("range_change", target=target, outcome="request_error", error=str(exc))
                            note(f"range request {target} failed: {exc}")

                if now >= next_sample:
                    next_sample += 60
                    diagnostics = controller_state().get("diagnostics") or {}
                    writer.writerow((stamp(), round((now - hold_start) / 60, 1), last.get("streaming"),
                                     last.get("range"), frames_changed,
                                     diagnostics.get("image_packets_per_second"),
                                     last.get("raw_autosaved_clips"), last.get("echogram_autosaved_clips"),
                                     last.get("recording"), len(INIT_50227), len(stalls),
                                     round(shutil.disk_usage(OUT).free / 1e9, 1)))
                    samples.flush()
                    frames_changed = 0
                    minute = round((now - hold_start) / 60)
                    if minute % 10 == 0:
                        note(f"{minute} min: streaming={last.get('streaming')} range={last.get('range')} "
                             f"raw clips={last.get('raw_autosaved_clips')} "
                             f"echogram clips={last.get('echogram_autosaved_clips')} "
                             f"50227 inits={len(INIT_50227)} stalls={len(stalls)}")
                STOP.wait(1)
        if stall_from is not None:
            stalls.append(round(time.monotonic() - stall_from, 1))
        if STOP.is_set():
            status = "stopped by request"
    except (OSError, RuntimeError, ValueError, KeyError, queue.Empty) as exc:
        status = f"aborted: {type(exc).__name__} {exc}"
        note(status)
    finally:
        held = time.monotonic() - started
        cleanup = "clean"
        exit_code = None
        try:
            if origin is None:
                raise RuntimeError("controller never became ready")
            state = api(origin, "/api/status")
            if state["running"]:
                api(origin, "/api/session/stop", {})
                until = time.monotonic() + 60
                while state["running"] and time.monotonic() < until:
                    time.sleep(.5)
                    state = api(origin, "/api/status")
            exit_code = state.get("exit_code")
            if state["running"] or state.get("network_recovery_pending"):
                cleanup = "engine stop or network restoration unconfirmed"
            api(origin, "/api/shutdown", {})
            controller.wait(timeout=30)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            cleanup = f"cleanup problem: {exc}"
            subprocess.run(["sudo", "-n", "kill", "-TERM", str(controller.pid)], timeout=4, check=False)
        time.sleep(1)
        counts, sizes = recorded_files(recordings)
        gaps = [round(b - a, 1) for a, b in zip(INIT_50227, INIT_50227[1:])]
        if pending:
            ranges.append(dict(target=pending[0], previous=pending[2], outcome="unfinished"))
        failures = run_failures(
            ranges=ranges, stalls=stalls, sizes=sizes, save_frames=not args.no_frames,
            exit_code=exit_code, tracebacks=COUNTS["tracebacks"], recording_error=last.get("recording_error"),
        )
        if counts[".inprogress"] or counts[".part"]:
            failures.append("unfinalized recording files")
        if status == "completed" and (failures or cleanup != "clean"):
            status = "failed"
        passed = sum(r["outcome"] == "pass" for r in ranges)
        body = [
            f"Status: {status}",
            *(f"Failure: {reason}" for reason in failures),
            f"Session length: {held / 60:.1f} min of {args.hours * 60:.0f} planned",
            f"Stream stalls (> {STALL_SECONDS} s without a new frame): {len(stalls)}"
            + (f"; lengths s: {stalls}" if stalls else ""),
            f"Range changes: {passed} confirmed of {len(ranges)} requested",
            *(f"  FAILED {r.get('previous')} -> {r['target']}: {r['outcome']} ({r.get('notice')})"
              for r in ranges if r["outcome"] != "pass"),
            f"Range command retries logged: {COUNTS['range_retries']}",
            f"Autosaved clips reported by viewer: raw {last.get('raw_autosaved_clips')}, "
            f"echogram {last.get('echogram_autosaved_clips')}",
            "Files saved: " + (", ".join(f"{counts[k]} {k} ({sizes[k] / 1e9:.2f} GB)"
                                         for k in sorted(counts)) or "none"),
            f"Total saved: {sum(sizes.values()) / 1e9:.2f} GB; free space left: "
            f"{shutil.disk_usage(OUT).free / 1e9:.0f} GB",
            f"TCP 50227 initializations: {len(INIT_50227)}"
            + (f"; seconds between them: min {min(gaps)}, max {max(gaps)}" if gaps else ""),
            f"Viewer status poll errors: {poll_errors}; tracebacks in log: {COUNTS['tracebacks']}; "
            f"'Network is unreachable' lines: {COUNTS['unreachable']}",
            f"Engine exit code: {exit_code}; cleanup: {cleanup}",
        ]
        (OUT / "summary.txt").write_text("\n".join(body) + "\n")
        event("run_end", status=status, minutes=round(held / 60, 1), stalls=stalls,
              ranges_passed=passed, ranges_requested=len(ranges), tcp50227_inits=len(INIT_50227),
              cleanup=cleanup, failures=failures)
        note("finished; " + "; ".join(body[:4]))
    return 0 if status == "completed" and cleanup == "clean" else 1


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: STOP.set())
    raise SystemExit(main())
