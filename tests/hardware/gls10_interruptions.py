"""Cut GLS10 power or Ethernet during live OpenScope sessions and check recovery.

Switches a KORAD KA3005P bench supply over USB serial and interrupts the
dedicated sonar interface, reusing the qualification campaign's controller,
viewer and command checks. Scenarios:

  cold_start      supply off for --cold-off s, on, wait for link, then start
  cold_app_first  supply off for --cold-off s, start the session, then power on
  power_blip      supply off for each --durations value while streaming
  blackout        drop all traffic on the interface with nftables; carrier stays up
  link_down       ip link down/up (also flushes the permanent GLS10 neighbor entry)
  mid_disable     power cut one second after a Disable request
  mid_range       power cut just after a range request
  recording       power cut while recording video and JPEG frames
  cable_pull      the operator unplugs and replugs the cable (--manual only)

After each cut the trial waits for images to resume, checks that the viewer's
sonar state and range agree with what the device reports, then requires a
confirmed range change and a Disable/Enable pair on the recovered session.
"""
import argparse
import collections
import json
from pathlib import Path
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time

import serial

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gls10_campaign as camp  # noqa: E402
from gls10_long_run import recorded_files  # noqa: E402

PSU_PORT = "/dev/serial/by-id/usb-Korad_Usb_USB_Virtual_COM_43925973FFFF-if00"
DEFAULT_SCENARIOS = ("cold_start", "cold_app_first", "power_blip", "blackout",
                     "link_down", "mid_disable", "mid_range", "recording")
SCENARIOS = DEFAULT_SCENARIOS + ("cable_pull",)
COLD = {"cold_start", "cold_app_first"}
NFT_TABLE = "openscope_interrupt"
OUTPUT_ON = 0x40  # KA3005P STATUS? bit 6
VIDEO_SUFFIXES = (".mp4", ".avi", ".mkv", ".m4v")
FUNCTIONAL_TARGETS = (35, 50, 10, 80)
TRIALS = []
DONE = threading.Event()
SUPPLY = None
INTERFACE = None
ARGS = None
ALTERED = set()


class Supply:
    """Minimal KA3005P serial client; replies carry no terminator."""

    def __init__(self, port):
        self.port = serial.Serial(port, 9600, timeout=1)
        self.lock = threading.Lock()

    def query(self, command, size):
        with self.lock:
            self.port.reset_input_buffer()
            self.port.write(command.encode())
            reply = self.port.read(size)
            time.sleep(.05)
        if len(reply) != size:
            raise OSError(f"KORAD gave no reply to {command}")
        return reply

    def number(self, command):
        return float(self.query(command, 5).decode())

    def is_on(self):
        return bool(self.query("STATUS?", 1)[0] & OUTPUT_ON)

    def identity(self):
        with self.lock:
            self.port.reset_input_buffer()
            self.port.write(b"*IDN?")
            time.sleep(.3)
            return self.port.read(64).decode(errors="replace")

    def output(self, on):
        for _ in range(3):
            with self.lock:
                self.port.write(b"OUT1" if on else b"OUT0")
                time.sleep(.1)
            if self.is_on() == on:
                camp.event("supply_output", on=on)
                return time.monotonic()
        raise OSError(f"KORAD output did not switch {'on' if on else 'off'}")


def link():
    try:
        return Path(f"/sys/class/net/{INTERFACE}/operstate").read_text().strip()
    except OSError:
        return "missing"


def wait_link(state, timeout):
    start = time.monotonic()
    while time.monotonic() - start < timeout and not camp.STOP.is_set():
        if link() == state:
            return round(time.monotonic() - start, 2)
        camp.STOP.wait(.1)
    return None


def sample_supply(path):
    with path.open("a", buffering=1) as stream:
        if stream.tell() == 0:
            stream.write("time,monotonic,output_on,volts,amps,link\n")
        while not DONE.is_set():
            try:
                on, volts, amps = SUPPLY.is_on(), SUPPLY.number("VOUT1?"), SUPPLY.number("IOUT1?")
                stream.write(f"{camp.stamp()},{time.monotonic():.2f},{int(on)},{volts},{amps},{link()}\n")
            except (OSError, ValueError) as exc:
                camp.event("supply_sample_error", error=str(exc))
            DONE.wait(.5)


def keep_sudo():
    """Refresh the sudo timestamp; trials call sudo for longer than its timeout."""
    while not DONE.wait(60):
        if subprocess.run(["sudo", "-n", "-v"], capture_output=True).returncode:
            camp.alert("sudo credentials expired; network cuts will fail")


def sudo(*command, stdin=None, check=True):
    result = subprocess.run(["sudo", "-n", *command], input=stdin, capture_output=True,
                            text=True, timeout=10)
    if check and result.returncode:
        raise OSError(f"{' '.join(command)}: {(result.stderr or result.stdout).strip()}")
    return result


def blackout(on):
    if on:
        sudo("nft", "-f", "-", stdin=(
            f"table netdev {NFT_TABLE} {{\n"
            f'  chain ingress {{ type filter hook ingress device "{INTERFACE}" priority -500; policy drop; }}\n'
            f'  chain egress {{ type filter hook egress device "{INTERFACE}" priority -500; policy drop; }}\n'
            "}\n"))
        ALTERED.add("blackout")
    else:
        deleted = sudo("nft", "delete", "table", "netdev", NFT_TABLE, check=False)
        if deleted.returncode:
            # Only an already-absent table counts as restored; anything else
            # (sudo expired, nft error) may leave the interface dropping traffic.
            listed = sudo("nft", "list", "table", "netdev", NFT_TABLE, check=False)
            if listed.returncode == 0 or "No such file" not in listed.stderr:
                raise OSError(f"nft table {NFT_TABLE} may still be blocking {INTERFACE}: "
                              f"{(deleted.stderr or deleted.stdout).strip()}")
        ALTERED.discard("blackout")


def link_admin(up):
    sudo("ip", "link", "set", "dev", INTERFACE, "up" if up else "down")
    (ALTERED.discard if up else ALTERED.add)("link_down")


def restore_everything():
    """Leave the bench usable whatever happened; safe to call repeatedly."""
    problems = []
    for name, action in (("blackout", lambda: blackout(False)),
                         ("link_down", lambda: link_admin(True)),
                         ("supply", lambda: SUPPLY.output(True))):
        try:
            if name == "supply":
                if not SUPPLY.is_on():
                    action()
            elif name in ALTERED:
                action()
        except (OSError, subprocess.TimeoutExpired) as exc:
            problems.append(f"restore {name}: {exc}")
    for problem in problems:
        camp.alert(problem)
    return problems


class Interruption(camp.Trial):
    def __init__(self, number, scenario, seconds, origin):
        super().__init__(number, number, origin)
        self.scenario, self.seconds = scenario, seconds
        self.limit = time.monotonic() + 7200
        self.recordings = camp.OUTPUT / "recordings" / f"trial-{number:04d}"
        self.info.update(scenario=scenario, seconds=seconds)
        self.stalled = False

    def latest_base(self):
        found = camp.BASE_RE.findall(self.log())
        return int(found[-1], 16) if found else None

    def view_quietly(self):
        try:
            return self.view()
        except (OSError, RuntimeError):
            return {}

    def watch(self, seconds):
        """Wait out a cut while noting whether the viewer saw the stream stop."""
        until = time.monotonic() + seconds
        while time.monotonic() < until and not camp.STOP.is_set():
            view = self.view_quietly()
            if view and not view.get("streaming"):
                self.stalled = True
            camp.STOP.wait(min(.25, max(0, until - time.monotonic())))

    def start_session(self, timeout, on_at=None):
        self.recordings.mkdir(parents=True, exist_ok=True)
        camp.api(self.origin, "/api/session/start", dict(
            interface=INTERFACE, save_root=str(self.recordings), startup_range="none",
            autosave_raw=False, autosave_echogram=False,
            save_frames=self.scenario == "recording", autosave_minutes=10,
            auto_configure_interface=True, debug=False))
        start = time.monotonic()
        enabled_at = []

        def ready(view):
            log = self.log()
            ports = {port for port, size in camp.INIT_RE.findall(log)
                     if int(size) >= (16 if port == "50224" else 1)}
            if {"50900", "50224", "50227"} <= ports and camp.BASE_RE.search(log):
                if (view.get("streaming") and view.get("sonar_enabled") is True
                        and view.get("range") in camp.RANGES and view.get("frame_sequence", 0) > 1):
                    return "pass"
                # The GLS10 keeps sonar disabled across sessions and power
                # cycles. Rely on the viewer's own "connected but silent"
                # detection, then press Enable once, as a user would.
                if (not enabled_at and time.monotonic() - start > 8
                        and view.get("no_signal_state") == "waiting"
                        and view.get("gls10_connected") is True
                        and view.get("sonar_enabled") is not True
                        and not view.get("sonar_pending")):
                    enabled_at.append(round(time.monotonic() - start, 2))
                    camp.event("sonar_off_at_start", trial=self.number, after_s=enabled_at[0])
                    camp.progress(f"trial {self.number}: GLS10 connected with sonar off; pressing Enable")
                    self.action("toggle_sonar")
            return None

        try:
            outcome, view = self.wait_for(ready, timeout, "startup")
        except RuntimeError as exc:
            outcome, view = "engine_stopped", {}
            self.info["startup_error"] = str(exc)
        evidence = {"sonar_off_at_start": bool(enabled_at),
                    "gls10_connected": view.get("gls10_connected"),
                    "no_signal_state": view.get("no_signal_state")}
        if enabled_at:
            evidence["enable_pressed_after_s"] = enabled_at[0]
            self.info["sonar_off_at_start"] = True
        if on_at is not None:
            evidence["seconds_from_power_on"] = round(time.monotonic() - on_at, 2)
        self.save("startup", outcome, start, view, reason=self.info.get("startup_error"), **evidence)
        if outcome == "pass":
            self.info["base"] = self.latest_base()
            self.info["startup_s"] = round(time.monotonic() - start, 2)
            self.info.update(evidence)
        return outcome == "pass", view

    def interrupt(self, kind, seconds):
        """Apply one cut and always undo it; returns (cut start, restore time)."""
        self.stalled = False
        started = time.monotonic()
        try:
            if kind == "power":
                started = SUPPLY.output(False)
            elif kind == "blackout":
                blackout(True)
            elif kind == "link_down":
                link_admin(False)
            elif kind == "cable_pull":
                camp.progress(f"OPERATOR: unplug the Ethernet cable from {INTERFACE} now")
                if wait_link("down", 300) is None:
                    raise RuntimeError("cable pull not detected within 300 s")
                started = time.monotonic()
                camp.progress(f"Cable out; plug it back in after about {seconds:g} s")
            camp.event("cut", trial=self.number, cut=kind, seconds=seconds)
            self.watch(seconds)
        finally:
            if kind == "power":
                SUPPLY.output(True)
            elif kind == "blackout":
                blackout(False)
            elif kind == "link_down":
                link_admin(True)
            elif kind == "cable_pull":
                camp.progress(f"OPERATOR: plug the Ethernet cable back into {INTERFACE}")
                if wait_link("up", 600) is None:
                    raise RuntimeError("cable not reconnected within 600 s")
            restored = time.monotonic()
            camp.event("restore", trial=self.number, cut=kind,
                       held_s=round(restored - started, 2))
        self.info["cut_held_s"] = round(restored - started, 2)
        return started, restored

    def control_session_back(self, offset):
        """Fresh evidence since ``offset``: a new TCP 50224 session, then a TCP
        50227 heartbeat opened after it. The viewer's disabled state alone can be
        left over from before the cut."""
        log = self.log(offset)
        base = log.rfind("session relocation base:")
        return base >= 0 and "Started TCP 50227 identity heartbeat" in log[base:]

    def await_recovery(self, restored, before_frame, offset, allow_disabled=False):
        start = time.monotonic()
        previous = [before_frame]
        link_up = wait_link("up", ARGS.recovery_timeout)
        self.info["link_up_after_restore_s"] = link_up

        def resumed(view):
            if not view.get("streaming"):
                self.stalled = True
                if (allow_disabled and link_up is not None
                        and view.get("sonar_enabled") is False
                        and view.get("sonar_transition") in ("confirmed", "failed")
                        and not view.get("sonar_pending")
                        and self.control_session_back(offset)):
                    return "pass_disabled"
                return None
            frame = view.get("frame_id")
            if frame is not None and frame not in previous:
                if len(previous) > 1:  # two fresh device frames: images really flow
                    return "pass"
                previous.append(frame)
            return None

        outcome, view = self.wait_for(resumed, ARGS.recovery_timeout, "recovery")
        log = self.log(offset)
        reinit = len(camp.BASE_RE.findall(log))
        self.info.update(recovery_s=round(time.monotonic() - restored, 2),
                         stall_seen=self.stalled, reinitializations=reinit)
        self.save("recovery", "pass" if outcome.startswith("pass") else outcome, start, view,
                  reason=f"{outcome}; stall seen={self.stalled}; new sessions={reinit}",
                  seconds_after_restore=self.info["recovery_s"], stall_seen=self.stalled,
                  reinitializations=reinit, link_up_after_restore_s=link_up)
        if reinit:
            self.info["base"] = self.latest_base()
        return outcome.startswith("pass"), view

    def device_range(self):
        """Newest range the GLS10's own frames reported (logged on change)."""
        reports = camp.REPORT_RE.findall(self.log())
        return reports[-1][1] if reports else None

    def consistency(self, view, range_before, expected):
        """Viewer and device agree, and the device is at ``expected``: the range
        the user last asked for, which OpenScope must restore after a cut."""
        start = time.monotonic()
        self.wait_for(lambda _view: None, 5, "settle")
        latest = self.view_quietly() or view
        problems = []
        if bool(latest.get("streaming")) != bool(latest.get("sonar_enabled")):
            problems.append(f"streaming={latest.get('streaming')} but sonar_enabled={latest.get('sonar_enabled')}")
        if latest.get("range_pending") or latest.get("sonar_pending") not in (None, False):
            problems.append("a command is still pending after recovery")
        # Without images the last frame report predates the cut; the device
        # range is judged after Enable instead (see functional).
        device = self.device_range() if latest.get("streaming") else None
        preserved = None
        if latest.get("streaming"):
            if device is None:
                problems.append("no frame-reported range while streaming")
            elif str(latest.get("range")) != device:
                problems.append(f"viewer range {latest.get('range')} but frames report {device}")
            # Judge the device, not the viewer: the viewer can hold a stale range.
            preserved = device == str(expected)
            if device is not None and not preserved:
                problems.append(f"device range {device} but expected {expected}")
        self.info.update(range_before=range_before, range_expected=expected,
                         range_after_viewer=latest.get("range"),
                         range_after_device=device, range_preserved=preserved,
                         stale_range_display=any(p.startswith("viewer range") for p in problems))
        self.save("consistency", "fail" if problems else "pass", start, latest,
                  reason="; ".join(problems) or None, device_range=device,
                  range_before=range_before, range_expected=expected,
                  range_preserved=preserved)
        return latest

    def range_after_enable(self, state, expected):
        """Judge the restored range once images return after Enable."""
        start = time.monotonic()
        self.wait_for(lambda _view: None, 3, "settle")
        latest = self.view_quietly() or state
        device = self.device_range()
        preserved = device == str(expected)
        self.info.update(range_after_device=device, range_after_viewer=latest.get("range"),
                         range_preserved=preserved)
        self.save("range_after_enable", "pass" if preserved else "fail", start, latest,
                  target=expected, reason=None if preserved else
                  f"device range {device} but expected {expected}",
                  device_range=device, range_preserved=preserved)
        return latest

    def functional(self, state, expected=None):
        if state.get("sonar_enabled") is False:
            state = self.transition(True, "enable_after_recovery", state)
            if (expected is not None and state.get("streaming")
                    and self.info.get("range_preserved") is None and not camp.STOP.is_set()):
                state = self.range_after_enable(state, expected)
        if not state.get("streaming") or camp.STOP.is_set():
            return state
        target = next(value for value in FUNCTIONAL_TARGETS if value != state.get("range"))
        state = self.range_change("set_range", state, target)
        if camp.STOP.is_set():
            return state
        state = self.transition(False, "disable", state)
        if state.get("sonar_enabled") is False and not camp.STOP.is_set():
            state = self.transition(True, "enable", state)
        return state

    def run(self):
        camp.event("trial_start", trial=self.number, scenario=self.scenario,
                   seconds=self.seconds, log_offset=self.log_offset)
        camp.progress(f"trial {self.number} {self.scenario} {self.seconds:g}s starting")
        if self.scenario in COLD:
            return self.run_cold()
        if wait_link("up", 120) is None:
            raise RuntimeError(f"{INTERFACE} link not up before the trial")
        ok, state = self.start_session(60)
        if not ok or camp.STOP.is_set():
            return
        state = self.range_change("set_range", state, 20)  # a non-default state to detect resets
        range_before = state.get("range")
        if self.scenario == "recording":
            self.action("set_recording_formats", value={"video": True, "frames": True})
            self.action("toggle_recording")
            outcome, state = self.wait_for(lambda v: "pass" if v.get("recording") else None, 15, "recording")
            self.save("recording_started", outcome, time.monotonic(), state)
            if outcome != "pass":
                return
            self.watch(15)
        before_frame = (self.view_quietly() or state).get("frame_id")
        offset = (camp.DIRECTORY / "controller.log").stat().st_size
        allow_disabled = False
        expected_range = range_before
        if self.scenario == "mid_disable":
            self.action("toggle_sonar")
            camp.STOP.wait(1.0)
            allow_disabled = True
        elif self.scenario == "mid_range":
            self.action("set_range", value=50)
            expected_range = 50  # the newest request must win after the cut
            camp.STOP.wait(.3)
        kind = {"power_blip": "power", "mid_disable": "power", "mid_range": "power",
                "recording": "power"}.get(self.scenario, self.scenario)
        _, restored = self.interrupt(kind, self.seconds)
        ok, state = self.await_recovery(restored, before_frame, offset, allow_disabled)
        if not ok or camp.STOP.is_set():
            return
        state = self.consistency(state, range_before, expected_range)
        state = self.functional(state, expected_range)
        if self.scenario == "recording" and not camp.STOP.is_set():
            self.watch(10)
            view = self.view_quietly() or state
            start = time.monotonic()
            if view.get("recording"):
                self.action("toggle_recording")
                outcome, view = self.wait_for(lambda v: "pass" if not v.get("recording") else None, 30, "stop_recording")
            else:
                outcome = "recording_stopped_by_cut"
            self.save("recording_finished", outcome, start, view,
                      reason=view.get("recording_error"))

    def run_cold(self):
        if camp.STOP.is_set():
            return
        SUPPLY.output(False)
        camp.progress(f"trial {self.number}: GLS10 unpowered for {self.seconds:g} s (cold hold)")
        self.watch(self.seconds)
        if camp.STOP.is_set():
            return
        if self.scenario == "cold_app_first":
            # The engine's passive MAC-learning window is 45 s from session
            # start, so this shows whether the GLS10 boots fast enough for a
            # user who opens OpenScope and powers the sonar at the same time.
            def power_on():
                camp.STOP.wait(2)
                SUPPLY.output(True)
            switch = threading.Thread(target=power_on, daemon=True)
            switch.start()
            ok, state = self.start_session(ARGS.recovery_timeout, on_at=time.monotonic() + 2)
            switch.join(timeout=10)
        else:
            on_at = SUPPLY.output(True)
            self.info["link_up_after_power_s"] = wait_link("up", 120)
            ok, state = self.start_session(ARGS.recovery_timeout, on_at=on_at)
        if ok and not camp.STOP.is_set():
            self.functional(state)

    def finish(self):
        interrupted = camp.STOP.is_set()
        issues = list(restore_everything())
        if issues:
            # The bench may still be cut off; later trials would mean nothing.
            camp.STOP.set()
        try:
            state = self.controller()
            if state["running"]:
                camp.api(self.origin, "/api/session/stop", {})
                until = time.monotonic() + 30
                while state["running"] and time.monotonic() < until:
                    time.sleep(.25)
                    state = self.controller()
            if state["running"] or state.get("network_recovery_pending"):
                raise RuntimeError("engine stop or network restoration unconfirmed")
            if state["exit_code"] not in (None, 0):
                issues.append(f"Engine exit code {state['exit_code']}")
        except (OSError, RuntimeError, ValueError) as exc:
            issues.append(f"Cleanup: {exc}")
            camp.STOP.set()
        log = self.log()
        (camp.DIRECTORY / f"trial-{self.number:04d}.log").write_text(log)
        if "Traceback" in log:
            issues.append("Engine traceback in log")
        if self.info.get("error"):
            issues.append(self.info["error"])
        checks = [r for r in camp.RESULTS if r["trial"] == self.number]
        issues.extend(f"{r['action']} target={r['target']}: {r['outcome']} "
                      f"({r['reason'] or r['notice'] or ''})"
                      for r in checks if r["outcome"] != "pass")
        if self.scenario == "recording":
            time.sleep(1)
            counts, sizes = recorded_files(self.recordings)
            self.info["recorded"] = dict(counts)
            if counts[".inprogress"] or counts[".part"]:
                issues.append("unfinalized recording files")
            if not any(sizes[suffix] for suffix in VIDEO_SUFFIXES):
                issues.append("no recorded video")
            if not sizes[".jpg"]:
                issues.append("no recorded JPEG frames")
        expected = {"startup"} | ({"recovery", "consistency"} if self.scenario not in COLD else set())
        if not expected <= {r["action"] for r in checks} and not interrupted:
            issues.append("Required checks incomplete")
        outcome = "interrupted" if interrupted else "fail" if issues else "pass"
        # A stale range display alone is a reported finding, not a broken bench.
        self.info["halts_run"] = outcome == "fail" and not all(
            issue.startswith("consistency ") for issue in issues)
        self.info.update(outcome=outcome, issues=issues, completed_at=camp.stamp(),
                         elapsed_s=round(time.monotonic() - self.started, 2),
                         raw_log=f"trial-{self.number:04d}.log",
                         session_bases=camp.BASE_RE.findall(log))
        self.info.pop("base", None)
        TRIALS.append(self.info)
        camp.event("trial_end", **self.info)
        camp.progress(f"trial {self.number} {self.scenario} {self.seconds:g}s {outcome}"
                      + (": " + "; ".join(issues) if issues else ""))
        if issues:
            camp.alert(f"Trial {self.number} {self.scenario}: " + "; ".join(issues))
        write_summary("running")


def write_summary(phase):
    groups = collections.defaultdict(list)
    for trial in TRIALS:
        groups[(trial["scenario"], trial["seconds"])].append(trial)
    lines = [f"Status: {phase}",
             f"Trials {len(TRIALS)}; passed {sum(t['outcome'] == 'pass' for t in TRIALS)}; "
             f"failed {sum(t['outcome'] == 'fail' for t in TRIALS)}", "",
             "scenario        cut_s  n  pass  recovery_s(median/max)  stall  new_session  range_kept  stale_range  power_on_to_stream_s"]
    for (scenario, seconds), rows in sorted(groups.items()):
        recovery = [t["recovery_s"] for t in rows if t.get("recovery_s") is not None]
        stream = [t["seconds_from_power_on"] for t in rows if t.get("seconds_from_power_on") is not None]
        lines.append(
            f"{scenario:<15} {seconds:>5g} {len(rows):>2} {sum(t['outcome'] == 'pass' for t in rows):>5}  "
            f"{(f'{statistics.median(recovery):.1f}/{max(recovery):.1f}' if recovery else '-'):>22}  "
            f"{sum(bool(t.get('stall_seen')) for t in rows):>5}  "
            f"{sum(bool(t.get('reinitializations')) for t in rows):>11}  "
            f"{sum(bool(t.get('range_preserved')) for t in rows):>10}  "
            f"{sum(bool(t.get('stale_range_display')) for t in rows):>11}  "
            f"{(f'{statistics.median(stream):.1f}' if stream else '-'):>20}")
    off = [t for t in TRIALS if t.get("sonar_off_at_start")]
    lines += ["", f"Sessions that found the GLS10 connected with sonar off and pressed Enable: {len(off)}"
              + (f" (trials {', '.join(str(t['trial']) for t in off)})" if off else "")]
    lines += ["", "Issues"]
    lines += [f"Trial {t['trial']} {t['scenario']} {t['seconds']:g}s: {issue}"
              for t in TRIALS for issue in t["issues"]]
    temp = camp.DIRECTORY / "summary.tmp"
    temp.write_text("\n".join(lines) + "\n")
    temp.replace(camp.DIRECTORY / "summary.txt")


def plan(args):
    trials = []
    for _ in range(args.repeat):
        for scenario in args.scenarios:
            if scenario in COLD:
                trials.append((scenario, args.cold_off))
            elif scenario in ("power_blip", "blackout", "cable_pull"):
                trials.extend((scenario, value) for value in args.durations)
            elif scenario == "link_down":
                trials.extend((scenario, value) for value in args.link_durations)
            else:
                trials.append((scenario, args.mid_cut))
    return trials


def run(trials):
    log = camp.DIRECTORY / "controller.log"
    log.touch()
    controller = subprocess.Popen(
        ["sudo", "-n", sys.executable, "-u", "backend/browser_controller.py",
         "--port", "0", "--viewer-port", "0", f"--auth-token={camp.TOKEN}",
         "--recordings-root", str(camp.OUTPUT / "recordings")],
        cwd=camp.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        stdin=subprocess.DEVNULL, process_group=0)
    threading.Thread(target=camp.capture, args=(controller,), daemon=True).start()
    origin, phase = None, "complete"
    try:
        origin = f"http://127.0.0.1:{camp.READY.get(timeout=20)}"
        for number, (scenario, seconds) in enumerate(trials, 1):
            if camp.STOP.is_set():
                break
            trial = Interruption(number, scenario, seconds, origin)
            try:
                trial.run()
            except (OSError, RuntimeError, ValueError, serial.SerialException) as exc:
                trial.info["error"] = f"{type(exc).__name__}: {exc}"
                camp.event("trial_error", trial=number, error=str(exc))
            finally:
                trial.finish()
            recent = [t for t in TRIALS if t["outcome"] != "interrupted"][-3:]
            if len(recent) == 3 and all(t.get("halts_run") for t in recent):
                phase = "stopped after three consecutive failed trials"
                camp.alert(phase)
                break
            if number < len(trials) and not camp.STOP.is_set():
                camp.progress(f"next trial in {ARGS.gap:g} s")
                camp.STOP.wait(ARGS.gap)
        if camp.STOP.is_set():
            phase = "stopped for operator request or cleanup error"
    except Exception as exc:  # keep cleanup below reachable for any failure
        phase = f"run stopped: {type(exc).__name__} {exc}"
        camp.alert(phase)
    finally:
        restore_everything()
        if controller.poll() is None:
            try:
                if origin is None:
                    raise RuntimeError("controller startup did not complete")
                camp.api(origin, "/api/shutdown", {})
                controller.wait(timeout=30)
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                subprocess.run(["sudo", "-n", "kill", "-TERM", str(controller.pid)], timeout=4, check=False)
        if ARGS.final_output == "off":
            try:
                SUPPLY.output(False)
            except OSError as exc:
                camp.alert(f"could not switch supply off: {exc}")
        camp.event("run_end", status=phase)
        write_summary(phase)
        camp.progress(f"{phase}; see {camp.DIRECTORY / 'summary.txt'}")
    return 0 if phase == "complete" else 1


def durations(text):
    values = [float(value) for value in text.split(",")]
    if not values or any(not 0 < value <= 600 for value in values):
        raise argparse.ArgumentTypeError("durations must be between 0 and 600 s")
    return values


def main():
    global SUPPLY, INTERFACE, ARGS
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=Path.cwd())
    parser.add_argument("--commit", required=True, help="full Git SHA of the candidate under test")
    parser.add_argument("--results", type=Path, required=True, help="new, empty results directory")
    parser.add_argument("--interface", required=True)
    parser.add_argument("--supply", default=PSU_PORT, help="KA3005P serial port")
    parser.add_argument("--volts", type=float, default=13.0, help="required supply setpoint")
    parser.add_argument("--scenarios", type=lambda text: text.split(","), default=list(DEFAULT_SCENARIOS),
                        help=f"comma-separated subset of {','.join(SCENARIOS)}")
    parser.add_argument("--durations", type=durations, default=[0.5, 2, 5, 10, 30],
                        help="cut lengths in seconds for power_blip, blackout and cable_pull")
    parser.add_argument("--link-durations", type=durations, default=[2, 10])
    parser.add_argument("--mid-cut", type=float, default=5, help="cut length for mid_* and recording")
    parser.add_argument("--cold-off", type=float, default=600, help="unpowered hold before a cold start")
    parser.add_argument("--recovery-timeout", type=float, default=180)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--gap", type=float, default=30, help="seconds between trials")
    parser.add_argument("--final-output", choices=("on", "off"), default="on",
                        help="leave the supply output in this state at the end")
    parser.add_argument("--manual", action="store_true", help="allow operator steps (cable_pull)")
    parser.add_argument("--hardware-ready", action="store_true", help="confirm lab approval and begin")
    ARGS = args = parser.parse_args()
    if not args.hardware_ready:
        parser.error("Physical testing requires --hardware-ready after lab approval")
    unknown = set(args.scenarios) - set(SCENARIOS)
    if unknown:
        parser.error(f"Unknown scenarios: {', '.join(sorted(unknown))}")
    if "cable_pull" in args.scenarios and not args.manual:
        parser.error("cable_pull needs an operator; add --manual")
    if not (1 <= args.repeat <= 100 and 0 <= args.gap <= 3600 and 0 < args.mid_cut <= 600
            and 0 <= args.cold_off <= 7200 and 30 <= args.recovery_timeout <= 900):
        parser.error("repeat, gap, mid-cut, cold-off or recovery-timeout out of range")
    camp.ROOT, camp.DIRECTORY = args.source.resolve(), args.results.resolve()
    camp.OUTPUT = camp.DIRECTORY / "session-data"
    camp.INTERFACE = INTERFACE = args.interface
    camp.TARGET, camp.GAP = 1, args.gap
    camp.update_summary = lambda phase: f"{len(TRIALS)} trials finished"
    sys.path.insert(0, str(camp.ROOT / "backend"))
    commit = camp.git("rev-parse", "HEAD")
    if commit != args.commit or camp.git("status", "--porcelain", "--untracked-files=no"):
        parser.error(f"Use a clean checkout of {args.commit}; found {commit}")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", INTERFACE) or INTERFACE == "lo" \
            or not Path(f"/sys/class/net/{INTERFACE}").exists():
        parser.error("Provide the existing dedicated sonar Ethernet interface")
    if shutil.which("nmcli"):
        states = dict(line.split(":", 1) for line in subprocess.check_output(
            ["nmcli", "-t", "-f", "DEVICE,STATE", "device"], text=True).splitlines() if ":" in line)
        if states.get(INTERFACE) != "unmanaged":
            parser.error(f"Run: sudo nmcli device set {INTERFACE} managed no")
    if subprocess.run(["sudo", "-n", "true"]).returncode:
        parser.error("Run sudo -v in this terminal first")
    if camp.DIRECTORY.exists() and any(camp.DIRECTORY.iterdir()):
        parser.error("Use a new, empty results directory")
    try:
        SUPPLY = Supply(args.supply)
        identity = SUPPLY.identity()
        vset, iset = SUPPLY.number("VSET1?"), SUPPLY.number("ISET1?")
    except (OSError, ValueError, serial.SerialException) as exc:
        parser.error(f"Cannot use the supply at {args.supply}: {exc}. Is this user in dialout?")
    if "KA3005P" not in identity:
        parser.error(f"Unexpected supply identity {identity!r}")
    if abs(vset - args.volts) > .02:
        parser.error(f"Supply is set to {vset} V, not {args.volts} V; set it on the front panel or pass --volts")
    if "blackout" in args.scenarios:
        try:
            blackout(True)
        except OSError as exc:
            parser.error(f"nftables netdev ingress/egress hooks unavailable: {exc}")
        finally:
            blackout(False)
    trials = plan(args)
    camp.DIRECTORY.mkdir(parents=True, exist_ok=True)
    camp.OUTPUT.mkdir(exist_ok=True)
    camp.event("run_start", version={
        "commit": commit, "interface": INTERFACE, "supply": identity.strip(),
        "vset": vset, "iset": iset, "runner": Path(__file__).name,
        "arguments": {key: value for key, value in vars(args).items() if key not in ("source", "results")},
        "plan": trials})
    camp.progress(f"{len(trials)} trials planned; supply {identity.strip()} at {vset} V / {iset} A")
    threading.Thread(target=sample_supply, args=(camp.DIRECTORY / "supply.csv",), daemon=True).start()
    threading.Thread(target=keep_sudo, daemon=True).start()
    try:
        if not SUPPLY.is_on():
            camp.progress("Switching the supply on and allowing 60 s for the GLS10 to boot")
            SUPPLY.output(True)
            camp.STOP.wait(60)
        return run(trials)
    finally:
        DONE.set()
        print(json.dumps({"results": str(camp.DIRECTORY)}))


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: camp.STOP.set())
    raise SystemExit(main())
