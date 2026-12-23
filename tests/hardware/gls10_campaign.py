"""Exercise OpenScope's local UI APIs against the attached GLS10."""
import argparse
import collections
import hashlib
import csv
import json
import os
from pathlib import Path
import queue
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from zoneinfo import ZoneInfo

# The viewer retries a pending Disable every second, but the GLS10 takes about
# 5-8 s to stop streaming, so a few retries per Disable are expected. Only a
# request that uses every retry is reported as unexpected: the first send is
# attempt 1 of SonarStateTracker.SONAR_MAX_ATTEMPTS (5) in
# backend/live_viewer/control.py, so at most 4 retries are logged.
DISABLE_RETRY_LIMIT = 4
STAGE_TOTALS = (10, 60, 300, 500)
BOUNDARIES = ("CA", "CB", "F3", "F4", "FB", "FC", "FD", "FE", "FF")
BASE_RE = re.compile(r"session relocation base: 0x([0-9a-f]+)")
PACKET_RE = re.compile(r"Set GLS10 range to (\S+) ft using base=0x([0-9a-f]+) packet=([0-9a-f]+)")
REPORT_RE = re.compile(r"GLS10 frame-reported range: ([0-9.]+) ft \(nearest setting: (\S+)\)")
INIT_RE = re.compile(r"TCP (50900|50224|50227) initialization response: (\d+) bytes")
RANGES = ("min", 7, 9, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70,
          75, 80, 90, 100, 110, 120, 135, 150, 175, 200)
STATUS_KEYS = ("streaming", "sonar_enabled", "sonar_pending", "sonar_transition",
               "range", "range_requested", "range_pending", "range_change_failed", "notice", "frame_sequence", "frame_id")
TOKEN = secrets.token_urlsafe()
READY = queue.Queue(maxsize=1)
HTTP = build_opener(ProxyHandler({}))
STOP = threading.Event()
RUN_STARTED = time.monotonic()
RESULTS = []
TRIALS = []


def stamp():
    # Looked up on use, not at import: Windows has no time zone database,
    # and the verdict helpers in this module are unit-tested there.
    return datetime.now(ZoneInfo("America/Los_Angeles")).isoformat(timespec="seconds")


def event(kind, **details):
    with (DIRECTORY / "events.jsonl").open("a") as stream:
        stream.write(json.dumps({"time": stamp(), "event": kind, **details}) + "\n")


def alert(message):
    with (DIRECTORY / "alerts.log").open("a") as stream:
        print(stamp(), message, file=stream)
    event("alert", message=message)


def progress(message):
    line = f"{stamp()} {message}"
    with (DIRECTORY / "progress.log").open("a") as stream:
        print(line, file=stream)
    print(line, flush=True)


def api(base, route, data=None):
    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    request = Request(base + route, headers=headers,
                      data=None if data is None else json.dumps(data).encode())
    try:
        with HTTP.open(request, timeout=4) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"{route} HTTP {error.code}: {error.read(400).decode(errors='replace')}") from error


def capture(proc):
    with (DIRECTORY / "controller.log").open("a", buffering=1) as log:
        for line in proc.stdout:
            if line.startswith("SONAR_CONTROLLER_READY "):
                data = json.loads(line.split(" ", 1)[1])
                READY.put(data["port"])
            log.write(f"{stamp()} {line.replace(TOKEN, '[redacted]')}")


def initialization_issues(port_counts, reopens_allowed):
    """Judge how often each control channel initialized during one trial.

    Every channel initializes exactly once. The exception is TCP 50227 in a
    trial with the five-minute hold: the GLS10 bench closed that connection
    about 30 s after each open and OpenScope reopened it (overnight run, Dec
    2026: 10 initializations per hold, no stalled frame). Those reopens are
    accepted only when ``reopens_allowed``: the hold kept its frames, Disable
    and Enable were confirmed after it, and cleanup was clean.
    """
    counts = dict(port_counts)
    if reopens_allowed and counts.get("50227", 0) > 1:
        counts["50227"] = 1
    if counts != {"50900": 1, "50224": 1, "50227": 1}:
        return [f"Expected one initialization on each control channel, got {dict(port_counts)}"]
    return []


def update_summary(phase):
    complete = [t for t in TRIALS if t["outcome"] in ("pass", "fail")]
    passed = sum(t["outcome"] == "pass" for t in complete)
    ranges = [r for r in RESULTS if r["range_attempted"]]
    observed = collections.Counter(t.get("base_low") for t in TRIALS)
    bases = [t["session_bases"][0] for t in complete if t.get("session_bases")]
    covered = collections.Counter(case for t in complete for case in t["exercised"])
    verified = {case for t in complete if t["outcome"] == "pass" for case in t["exercised"]}
    expected_cases = (*BOUNDARIES, "range ID wrap", "sonar +12 wrap", "range +4 wrap / rare class",
                      "range +2 wrap", "sonar +1 wrap", "Disable requested before 50227 ready",
                      "min legacy relocation", "selector bank carry", "selector bank borrow",
                      "selector without carry or borrow")
    stage_one = complete[:10]
    average = sum(t["elapsed_s"] for t in stage_one) / len(stage_one) if stage_one else 0
    remaining = max(0, TARGET - len(complete))
    eta = remaining * (average + GAP)
    body = [
        f"Status: {phase}",
        f"Completed {len(complete)}/{1 if TARGET == 1 else 500}; passed {passed}; failed {len(complete)-passed}; "
        f"interrupted {len(TRIALS)-len(complete)}",
        f"Success rate: {100 * passed / len(complete):.1f}%" if complete else "Success rate: pending",
        f"Range changes attempted {len(ranges)}; confirmed {sum(r['outcome'] == 'pass' for r in ranges)}",
        f"Initialized trials {len(bases)}; distinct full bases {len(set(bases))}",
        f"Low bytes observed: {dict(sorted((k, v) for k, v in observed.items() if k))}",
        f"Edge cases exercised: {dict(sorted(covered.items()))}",
        "Cases not exercised: " + (", ".join(missing_cases(expected_cases, covered)) or "none"),
        "Cases without a passing session: " + (", ".join(missing_cases(expected_cases, verified)) or "none"),
        f"Total trial time: {sum(t['elapsed_s'] for t in TRIALS)/60:.1f} min; "
        f"elapsed this launch: {(time.monotonic() - RUN_STARTED)/60:.1f} min",
        f"Mean trial time (first {len(stage_one)}): {average:.1f} s plus {GAP:g} s between trials",
        f"Estimated remaining in this stage: {eta/60:.1f} min" if average else "ETA pending",
        f"Projected time for 490 trials: {490 * (average + GAP)/3600:.2f} h" if len(stage_one) == 10 else
        "490-trial projection pending completion of stage 1",
        "Disable retries per trial (expected while the GLS10 stops streaming): "
        + str(dict(sorted(collections.Counter(t.get("disable_retries", 0) for t in complete).items()))),
        "TCP 50227 reopens by trial (accepted only in a clean five-minute hold): "
        + str({t["trial"]: t["tcp50227_reopens"] for t in TRIALS if t.get("tcp50227_reopens")}),
        "",
        "Unexpected behavior and unresolved observations",
    ]
    body.extend(f"Trial {t['trial']}: {detail}" for t in TRIALS for detail in t["issues"])
    body.extend(f"Trial {t['trial']}: Disable used all {t['disable_retries']} retries"
                for t in TRIALS if t.get("disable_retries", 0) >= DISABLE_RETRY_LIMIT)
    temp = DIRECTORY / "summary.tmp"
    temp.write_text("\n".join(body) + "\n")
    temp.replace(DIRECTORY / "summary.txt")
    return (f"{len(complete)}/{TARGET}, {len(complete)-passed} failed, "
            f"elapsed {(time.monotonic() - RUN_STARTED)/60:.1f} min, ETA {eta/60:.1f} min")


def missing_cases(sequence, present):
    return [case for case in sequence if case not in present]


def record(trial, action, outcome, start, view=None, target=None, reason=None, **evidence):
    view = view or {}
    row = {"trial": trial, "action": action, "outcome": outcome, "target": target,
           "elapsed_s": round(time.monotonic() - start, 2),
           "reason": reason, "range_attempted": evidence.get("range_attempted", False),
           "evidence": evidence, **{key: view.get(key) for key in STATUS_KEYS}}
    RESULTS.append(row)
    event("check", **row)
    if outcome not in ("pass", "skipped") and action != "startup":
        alert(f"Trial {trial} {action} {outcome}; target={target}; "
              f"confirmed range={row['range']}; {row['notice'] or reason or ''}")
    with (DIRECTORY / "checks.csv").open("a", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("time", *row))
        if stream.tell() == 0:
            writer.writeheader()
        writer.writerow({"time": stamp(), **row})
    progress(f"trial {trial} {action} target={target} {outcome} {row['elapsed_s']:.2f}s {row['notice'] or reason or ''}")
    return view


class Trial:
    def __init__(self, number, slot, origin):
        self.number = number
        self.slot = slot
        self.origin = origin
        self.viewer = None
        self.limit = time.monotonic() + 450
        self.started = time.monotonic()
        self.log_offset = (DIRECTORY / "controller.log").stat().st_size
        self.info = {"trial": number, "campaign_slot": slot, "started_at": stamp()}
        self.checked = collections.Counter()

    def controller(self):
        return api(self.origin, "/api/status")

    def view(self):
        if self.viewer is None:
            state = self.controller()
            if not state["running"]:
                raise RuntimeError(state.get("error") or state["message"])
            if not state["viewer_ready"]:
                return {}
            self.viewer = state["viewer_url"].rstrip("/")
        try:
            return api(self.viewer, "/api/status")
        except OSError:
            state = self.controller()
            if not state["running"]:
                raise RuntimeError(state.get("error") or state["message"])
            return {}

    def log(self, offset=None):
        with (DIRECTORY / "controller.log").open("rb") as stream:
            stream.seek(self.log_offset if offset is None else offset)
            return stream.read().decode(errors="replace")

    def action(self, name, **parameters):
        api(self.viewer, "/api/action", {"type": name, **parameters})


    def wait_for(self, test, timeout, stage):
        until = min(time.monotonic() + timeout, self.limit)
        last_seen = None
        next_progress = time.monotonic() + 60
        latest = {}
        while not STOP.is_set() and time.monotonic() < until:
            if time.monotonic() >= next_progress:
                progress(f"trial {self.number} still running {stage}; " + update_summary(stage))
                next_progress += 60
            result = self.view()
            if result:
                latest = result
                current = {key: latest.get(key) for key in STATUS_KEYS}
                if current != last_seen:
                    event("viewer_state", trial=self.number, stage=stage, **current)
                    last_seen = current
                outcome = test(latest)
                if outcome:
                    return outcome, latest
            STOP.wait(.25)
        return "timeout", latest

    def save(self, action, outcome, start, view=None, target=None, reason=None, **evidence):
        self.checked[action] += 1
        return record(self.number, action, outcome, start, view, target, reason, **evidence)

    def transition(self, enabled, label, previous):
        start = time.monotonic()
        ready_message = "Started TCP 50227 identity heartbeat"
        early = ready_message not in self.log()
        offset = (DIRECTORY / "controller.log").stat().st_size
        self.action("toggle_sonar")

        def completed(view):
            if view.get("sonar_transition") == "confirmed":
                if (view.get("sonar_enabled") is enabled and view.get("streaming") is enabled
                        and (not enabled or view.get("frame_id") not in (None, previous.get("frame_id")))):
                    return "pass"
            if (view.get("sonar_transition") == "failed" and
                    (view.get("sonar_pending") is None and
                     view.get("sonar_requested") is enabled)):
                if view.get("notice") != previous.get("notice") or view != previous:
                    return "fail"
            if view.get("notice") == "Sonar command did not reach the emulator":
                return "fail"
            return None

        outcome, latest = self.wait_for(completed, 35 if enabled else 23, label)
        if outcome == "pass" and not enabled:
            # frame_sequence also counts republished frozen frames, so use the
            # decoded device frame id to detect a stream that resumed.
            quiet_frame = latest.get("frame_id")
            check_until = min(time.monotonic() + 2.5, self.limit)
            while not STOP.is_set() and time.monotonic() < check_until:
                STOP.wait(.25)
                latest = self.view() or latest
                if latest.get("streaming") or latest.get("frame_id") != quiet_frame:
                    outcome = "resumed"
                    break
            state = self.controller()
            self.info["disable_diagnostics"] = state["diagnostics"]
            if outcome == "pass" and state["diagnostics"]["image_packets_per_second"]:
                outcome = "image_packets_detected"
                event("disable_observation", trial=self.number, **state["diagnostics"])
            if state["diagnostics"]["link_state"] != "active":
                outcome = "link_unverified"
        wire = self.log(offset)
        writes = wire.count("Enabled GLS10 sonar transmission" if enabled else "Disabled GLS10 sonar transmission")
        if outcome == "pass" and not writes:
            outcome = "dispatch_log_missing"
        if not enabled:
            full_log = self.log()
            request_at = full_log.find("Sonar disable request accepted")
            ready_at = full_log.find(ready_message)
            if request_at >= 0:
                early = ready_at < 0 or request_at < ready_at
            if early and (ready_at < 0 or full_log.find("Disabled GLS10 sonar transmission", ready_at) < 0):
                if writes:
                    outcome = "dispatch_order_unverified"
        base = self.info["base"]
        state_words = [(base & 0xffffff00) | ((base + delta) & 255)
                       for delta in (0, 12, 0 if enabled else 1, 1)]
        return self.save(label, outcome, start, latest,
                         command_id="0xbeef07d2", writes=writes,
                         requested_before_50227_ready=early,
                         expected_state_words=[f"0x{word:08x}" for word in state_words])

    def range_change(self, action, previous, target=None):
        start = time.monotonic()
        current = previous.get("range")
        if current not in RANGES or not previous.get("streaming"):
            return self.save(action, "skipped", start, previous, reason="no live, confirmed starting range")
        if target is None:
            step = -1 if action == "zoom_in" else 1
            index = RANGES.index(current) + step
            if not 0 <= index < len(RANGES):
                return self.save(action, "skipped", start, previous, reason="range already at endpoint")
            target = RANGES[index]
        if current == target:
            return previous
        offset = (DIRECTORY / "controller.log").stat().st_size
        self.action(action, **({"value": target} if action == "set_range" else {}))

        def completed(view):
            notice = view.get("notice") or ""
            if view.get("range_pending"):
                return None
            if (view.get("range") == target and notice == f"GLS10 confirmed range: {target} ft"
                    and view.get("streaming")):
                return "pass"
            if view.get("range_change_failed") and f"requested {target} ft," in notice:
                return "ignored_while_streaming" if view.get("streaming") and view.get("range") == current else "fail"
            return None

        outcome, latest = self.wait_for(completed, 14, action)
        wire = self.log(offset)
        packets = [(int(base, 16), bytes.fromhex(packet)) for value, base, packet
                   in PACKET_RE.findall(wire) if value == str(target)]
        base = self.info["base"]
        expected = tuple((base & 0xffffff00) | ((base + delta) & 255) for delta in (2, 0x35, 4))
        words = [tuple(int.from_bytes(packet[pos:pos+4], "little") for pos in (12, 16, 24))
                 for _, packet in packets]
        if outcome == "pass" and not packets:
            outcome = "dispatch_log_missing"
        if packets and (any(sent_base != base for sent_base, _ in packets) or any(row != expected for row in words)):
            outcome = "wrong_session_words"
        selector_case = None
        if packets and target == "min":
            selector_case = "min legacy relocation"
            expected_selector = (0x81096581 + base - 0x42465312) & 0xffffffff
            if any(int.from_bytes(packet[20:24], "little") != expected_selector for _, packet in packets):
                outcome = "wrong_range_selector"
        elif packets:
            from live_viewer.control import RANGE_VALUE_BYTES
            original = int.from_bytes(RANGE_VALUE_BYTES[target], "little")
            low_total = (original & 0xffffff) + (base & 0xffffff) - 0x465312
            selector_case = ("selector bank carry" if low_total > 0xffffff else
                             "selector bank borrow" if low_total < 0 else "selector without carry or borrow")
            expected_selector = ((((original >> 24) + (base >> 24) - 0x42) & 255) << 24
                                 | (low_total & 0xffffff))
            if any(int.from_bytes(packet[20:24], "little") != expected_selector for _, packet in packets):
                outcome = "wrong_range_selector"
        reports = REPORT_RE.findall(wire)
        return self.save(action, outcome, start, latest or previous, target,
                         range_attempted=True, initial_range=current, selector_case=selector_case,
                         observed_range=reports[-1][0] if reports else (latest or previous).get("range"),
                         observed_range_source="frame log feet" if reports else "viewer nearest setting",
                         command_ids=[f"0x{row[1]:08x}" for row in words],
                         range_packets=[packet.hex() for _, packet in packets],
                         expected_id=f"0x{expected[1]:08x}",
                         range_id_wrap=(base & 255) >= 0xcb)

    def run(self):
        event("trial_start", trial=self.number, campaign_slot=self.slot, log_offset=self.log_offset)
        progress(f"trial {self.number} starting")
        startup_range = "15" if self.slot % 5 == 0 else "none"
        api(self.origin, "/api/session/start", dict(
            interface=INTERFACE, save_root=str(OUTPUT / "recordings"), startup_range=startup_range,
            autosave_raw=False, autosave_echogram=False, save_frames=False,
            autosave_minutes=10, auto_configure_interface=True, debug=False))
        start = time.monotonic()

        def initialized(view):
            log = self.log()
            ports = {port for port, size in INIT_RE.findall(log)
                     if int(size) >= (16 if port == "50224" else 1)}
            required = {"50900", "50224"} if self.slot % 2 else {"50900", "50224", "50227"}
            if required <= ports and BASE_RE.search(log):
                if view.get("streaming") and view.get("sonar_enabled") is True and view.get("range") in RANGES:
                    if (view.get("frame_sequence", 0) > 1
                            and (startup_range == "none" or view.get("range") == int(startup_range))):
                        return "pass"
            return None

        outcome, state = self.wait_for(initialized, 40, "startup")
        self.save("startup", outcome, start, state, target=startup_range)
        if outcome != "pass" or STOP.is_set():
            return
        self.info["base"] = int(BASE_RE.search(self.log())[1], 16)
        state = self.transition(False, "disable", state)
        if STOP.is_set():
            return
        if state.get("sonar_enabled") is False:
            state = self.transition(True, "enable", state)
        targets = (15, 50, 20, 80, "min", 10)
        if self.slot == 1 or (self.info["base"] & 255) >= 0xfc:
            targets += tuple(value for value in RANGES if value not in targets)
        for target in targets:
            if STOP.is_set() or not state.get("streaming"):
                return
            state = self.range_change("set_range", state, target)
        state = self.range_change("set_range", state, 15)
        for action in ("zoom_in", "zoom_out"):
            if STOP.is_set():
                return
            state = self.range_change(action, state)
        if self.slot in STAGE_TOTALS and not STOP.is_set():
            start = time.monotonic()
            self.limit = max(self.limit, start + 310)
            frame_id = state.get("frame_id")
            last_frame_at = start

            def sustained(view):
                nonlocal frame_id, last_frame_at
                current = view.get("frame_id")
                now = time.monotonic()
                if not view.get("streaming") or now - last_frame_at > 5:
                    return "fail"
                if current is not None and current != frame_id:
                    frame_id, last_frame_at = current, now
                    if now - start >= 300:
                        return "pass"
                return None

            result, latest = self.wait_for(sustained, 305, "sustained_stream")
            self.save("sustained_stream", result, start, latest)
            if result == "pass" and not STOP.is_set():
                # TCP 50227 carries Enable and Disable and may have reopened
                # during the hold; show that sonar control still works.
                self.limit = max(self.limit, time.monotonic() + 75)
                state = self.transition(False, "disable_after_hold", latest)
                if state.get("sonar_enabled") is False and not STOP.is_set():
                    self.transition(True, "enable_after_hold", state)

    def cleanup(self):
        interrupted = STOP.is_set()
        issues = []
        try:
            state = self.controller()
            if state["running"]:
                api(self.origin, "/api/session/stop", {})
                until = time.monotonic() + 25
                while state["running"] and time.monotonic() < until:
                    time.sleep(.25)
                    state = self.controller()
            if state["running"] or state.get("network_recovery_pending"):
                raise RuntimeError("engine stop or network restoration unconfirmed")
            if state["exit_code"] not in (None, 0):
                issues.append(f"Engine exit code {state['exit_code']}")
        except (OSError, RuntimeError, ValueError) as exc:
            issues.append(f"Cleanup: {exc}")
            self.info["cleanup_error"] = str(exc)
            STOP.set()
        log = self.log()
        (DIRECTORY / f"trial-{self.number:04d}.log").write_text(log)
        bases = BASE_RE.findall(log)
        base = self.info.pop("base", int(bases[0], 16) if bases else None)
        low = None if base is None else base & 255
        checks = [r for r in RESULTS if r["trial"] == self.number]
        attempted_range = any(r["range_attempted"] for r in checks)
        attempted_sonar = any(r["action"] == "disable" for r in checks)
        exercised = sorted({r["evidence"]["selector_case"] for r in checks
                            if r["evidence"].get("selector_case")})
        if any(r["action"] == "disable" and r["evidence"].get("requested_before_50227_ready")
               for r in checks):
            exercised.append("Disable requested before 50227 ready")
        if base is not None and attempted_range and attempted_sonar:
            if f"{low:02X}" in BOUNDARIES:
                exercised.append(f"{low:02X}")
            if low >= 0xcb:
                exercised.append("range ID wrap")
            if low >= 0xf4:
                exercised.append("sonar +12 wrap")
            if low >= 0xfc:
                exercised.append("range +4 wrap / rare class")
            if low >= 0xfe:
                exercised.append("range +2 wrap")
            if low == 0xff:
                exercised.append("sonar +1 wrap")
        if self.info.get("error"):
            issues.append(self.info["error"])
        if len(bases) > 1:
            issues.append("Multiple 50224 initializations during one trial")
        port_counts = collections.Counter(port for port, size in INIT_RE.findall(log)
                                          if int(size) >= (16 if port == "50224" else 1))
        outcomes = {r["action"]: r["outcome"] for r in checks}
        hold_was_clean = not issues and all(
            outcomes.get(action) == "pass"
            for action in ("sustained_stream", "disable_after_hold", "enable_after_hold"))
        self.info["tcp50227_reopens"] = max(0, port_counts["50227"] - 1)
        issues.extend(initialization_issues(port_counts, hold_was_clean))
        issues.extend(f"{r['action']} target={r['target']}: {r['outcome']} "
                      f"(range={r['range']}, note={r['notice']})"
                      for r in checks if r["outcome"] != "pass")
        if not {"startup", "disable", "enable", "zoom_in", "zoom_out"} <= self.checked.keys():
            issues.append("Required checks incomplete")
        result = "interrupted" if interrupted else "fail" if issues else "pass"
        self.info.update(outcome=result, elapsed_s=round(time.monotonic() - self.started, 2),
                         completed_at=stamp(), session_bases=bases,
                         base_low=None if low is None else f"{low:02X}", exercised=exercised,
                         issues=issues, raw_log=f"trial-{self.number:04d}.log",
                         disable_outcome=next((r["outcome"] for r in checks if r["action"] == "disable"), "skipped"),
                         # The most any one Disable needed; a trial with the
                         # hold sends a second Disable after it.
                         disable_retries=max(
                             (request.count("Sonar disable still pending; retrying")
                              for request in log.split("Sonar disable request accepted")[1:]),
                             default=0))
        TRIALS.append(self.info)
        event("trial_end", **self.info)
        progress(f"trial {self.number} {result}; base low={self.info['base_low']}; "
                 + update_summary(f"finished trial {self.number}"))
        if issues:
            alert(f"Trial {self.number}: " + "; ".join(issues))


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def run_stage():
    OUTPUT.mkdir(exist_ok=True)
    log = DIRECTORY / "controller.log"
    log.touch()
    command = [
        "sudo", "-n", sys.executable, "-u", "backend/browser_controller.py",
        # One argument: a token can start with "-", which the controller's
        # parser would otherwise read as an option and refuse to start.
        "--port", "0", "--viewer-port", "0", f"--auth-token={TOKEN}",
        "--recordings-root", str(OUTPUT / "recordings"),
    ]
    controller = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True,
                                  stdin=subprocess.DEVNULL, process_group=0)
    reader = threading.Thread(target=capture, args=(controller,), daemon=True)
    reader.start()
    origin = None
    phase = "stage complete"
    try:
        origin = f"http://127.0.0.1:{READY.get(timeout=20)}"
        completed = sum(t["outcome"] in ("pass", "fail") for t in TRIALS)
        while completed < TARGET and not STOP.is_set():
            number = 1 + max((t["trial"] for t in TRIALS), default=0)
            trial = Trial(number, completed + 1, origin)
            try:
                trial.run()
            except (OSError, RuntimeError, ValueError) as exc:
                trial.info["error"] = str(exc)
                event("trial_error", trial=number, error=str(exc))
            finally:
                trial.cleanup()
            if trial.info.get("error"):
                STOP.set()
            if STOP.is_set():
                break
            completed += 1
            recent = [t for t in TRIALS if t["outcome"] != "interrupted"][-3:]
            if len(recent) == 3 and all(t["outcome"] == "fail" for t in recent):
                phase = "stopped after three consecutive failed sessions"
                alert(phase)
                break
            if completed < TARGET:
                until = time.monotonic() + GAP
                while not STOP.is_set() and time.monotonic() < until:
                    left = max(0, until - time.monotonic())
                    progress(f"Between trials; next session in {left:.0f}s")
                    STOP.wait(min(60, left))
        if STOP.is_set():
            phase = "stopped for operator request or infrastructure/cleanup error"
    except (OSError, RuntimeError, queue.Empty) as exc:
        phase = f"run stopped: {type(exc).__name__} {exc}"
        alert(phase)
    finally:
        if controller.poll() is None:
            try:
                if origin is None:
                    raise RuntimeError("controller startup did not complete")
                api(origin, "/api/shutdown", {})
                controller.wait(timeout=30)
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                subprocess.run(["sudo", "-n", "kill", "-TERM", str(controller.pid)], timeout=4, check=False)
                try:
                    controller.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    phase = "controller shutdown unconfirmed; inspect before resuming"
        reader.join(timeout=2)
        event("run_end", status=phase, elapsed_s=round(time.monotonic() - RUN_STARTED, 2))
        progress(phase + "; " + update_summary(phase))
    return 0 if phase == "stage complete" else 1


def main():
    global ROOT, DIRECTORY, OUTPUT, TARGET, INTERFACE, GAP
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path.cwd())
    parser.add_argument("--commit", required=True, help="full Git SHA of the candidate under test")
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--interface", required=True)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--stage", type=int, choices=range(1, 5), default=1)
    selection.add_argument("--one", action="store_true", help="run a single trial in a fresh results directory")
    parser.add_argument("--gap", type=float, default=180, help="seconds between sessions")
    parser.add_argument("--hardware-ready", action="store_true", help="confirm lab approval and begin")
    args = parser.parse_args()
    if not args.hardware_ready:
        parser.error("Physical testing requires --hardware-ready after lab approval")
    if not 0 <= args.gap <= 3600:
        parser.error("--gap must be between 0 and 3600 seconds")
    ROOT, DIRECTORY = args.source.resolve(), args.results.resolve()
    sys.path.insert(0, str(ROOT / "backend"))
    OUTPUT = DIRECTORY / "session-data"
    TARGET = 1 if args.one else STAGE_TOTALS[args.stage-1]
    INTERFACE, GAP = args.interface, args.gap
    commit = git("rev-parse", "HEAD")
    if commit != args.commit or git("status", "--porcelain", "--untracked-files=no"):
        parser.error(f"Use a clean checkout of {args.commit}; found {commit}")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", INTERFACE) or INTERFACE == "lo" or not Path(f"/sys/class/net/{INTERFACE}").exists():
        parser.error("Provide an existing dedicated Raspberry Pi Ethernet interface")
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    version = {"commit": commit, "interface": INTERFACE, "gap_seconds": GAP,
               "single_trial": args.one,
               "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    # Imported here: the verdict helpers above are unit-tested on Windows,
    # which has no fcntl.
    import fcntl
    with (DIRECTORY / "campaign.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Campaign already running in this results directory")
        journal = OUTPUT / "network-recovery.json"
        if journal.exists():
            parser.error(f"Recovery pending in {journal}; restore and inspect before resuming")
        history_path = DIRECTORY / "events.jsonl"
        if history_path.exists():
            try:
                history = [json.loads(line) for line in history_path.read_text().splitlines()]
            except json.JSONDecodeError:
                parser.error("Event log contains a partial or invalid record; preserve it and inspect before resuming")
            if not history or ({"single_trial": False, **history[0].get("version", {})} != version):
                parser.error("Use a new results directory for another version, interface or gap")
            RESULTS.extend(e for e in history if e["event"] == "check")
            TRIALS.extend(e for e in history if e["event"] == "trial_end")
            finished = {t["trial"] for t in TRIALS}
            for started in (e for e in history if e["event"] == "trial_start" and e["trial"] not in finished):
                interrupted = dict(trial=started["trial"], outcome="interrupted",
                                   elapsed_s=0, exercised=[], issues=["Previous launch ended mid-trial"])
                if "log_offset" in started:
                    with (DIRECTORY / "controller.log").open("rb") as raw:
                        raw.seek(started["log_offset"])
                        name = f"trial-{started['trial']:04d}.log"
                        (DIRECTORY / name).write_bytes(raw.read())
                        interrupted["raw_log"] = name
                TRIALS.append(interrupted)
                event("trial_end", **interrupted)
        completed = sum(t["outcome"] in ("pass", "fail") for t in TRIALS)
        if completed < (STAGE_TOTALS[args.stage-2] if args.stage > 1 else 0):
            parser.error("Complete the preceding stage first")
        if completed >= TARGET:
            progress(update_summary("stage already complete"))
            return 0
        if not os.access(DIRECTORY, os.W_OK):
            parser.error("Run the campaign as the lab user in a writable results directory")
        subprocess.run(["sudo", "-n", "true"], check=True)
        if subprocess.run(["ip", "link", "show", "dev", INTERFACE], capture_output=True).returncode:
            parser.error("Cannot inspect the dedicated Ethernet interface")
        if not history_path.exists():
            event("run_start", version=version)
        event("stage_start", stage=args.stage, target=TARGET, version=version,
              interface_snapshot=subprocess.check_output(
                  ["ip", "-j", "address", "show", "dev", INTERFACE], text=True).strip())
        update_summary("starting")
        return run_stage()


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: STOP.set())
    raise SystemExit(main())
