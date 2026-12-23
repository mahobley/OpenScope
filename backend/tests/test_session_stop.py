"""Stopping a session where the engine and viewer cannot be signalled."""

from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import browser_controller
from browser_controller import ControllerState, SessionConfig, build_emulator_command
import head_unit_emulator as emulator
from session_stop import watch_stop_file

BACKEND = Path(browser_controller.__file__).resolve().parent

# Stands in for the engine and the viewer it starts. Each watches the stop
# file as the real ones do. The viewer records that it finished its own
# cleanup, which an abrupt termination would skip.
FAKE_SESSION = """
import subprocess, sys, threading
from pathlib import Path

role, stop_file, marker, backend = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
sys.path.insert(0, backend)
from session_stop import watch_stop_file

stop = threading.Event()
watch_stop_file(stop_file, stop, interval=0.05)
if role == "engine":
    import head_unit_emulator as emulator
    viewer = subprocess.Popen([sys.executable, __file__, "viewer", *sys.argv[2:]])
    print("Head-unit emulator running", flush=True)
    stop.wait(60)
    emulator.stop_viewer(viewer, stop_file)
    raise SystemExit(0 if viewer.returncode == 0 else 3)
marker.with_suffix(".started").write_text("started")
if not stop.wait(60):
    raise SystemExit(4)
marker.write_text("finalized")
"""


def wait_for(condition, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def fake_session(tmp_path):
    script = tmp_path / "fake_session.py"
    script.write_text(FAKE_SESSION)
    return script, tmp_path / "viewer.marker"


def test_stop_file_sets_the_stop_event(tmp_path):
    stop_file = tmp_path / "stop"
    stop = threading.Event()
    watcher = watch_stop_file(stop_file, stop, interval=0.02)

    assert not stop.wait(0.2)
    stop_file.touch()

    assert stop.wait(5)
    watcher.join(timeout=5)
    assert not watcher.is_alive()


def test_engine_command_carries_the_stop_file_ahead_of_viewer_arguments(tmp_path):
    config = SessionConfig.from_json({
        "interface": "en7", "save_root": str(tmp_path), "session_name": "",
        "startup_range": "15", "autosave_raw": False, "autosave_echogram": False,
        "autosave_minutes": 5, "save_frames": True,
        "auto_configure_interface": True, "debug": False,
    })
    stop_file = tmp_path / "stop"

    command = build_emulator_command(config, 8766, executable="python", stop_file=stop_file)

    assert command[command.index("--stop-file") + 1] == str(stop_file)
    assert command.index("--stop-file") < command.index("--viewer-args")
    assert "--stop-file" not in build_emulator_command(config, 8766, executable="python")


def test_stop_request_creates_the_file_and_leaves_the_engine_running(tmp_path):
    class Process:
        pid = 1234

        def terminate(self):
            raise AssertionError("the engine must be left to stop by itself")

        kill = terminate

    stop_file = tmp_path / "stop"

    ControllerState._terminate_session(Process(), stop_file)

    assert stop_file.exists()


def test_forced_stop_on_windows_ends_the_engine_and_its_viewer(monkeypatch):
    calls = []

    class Process:
        pid = 4321

        def kill(self):
            calls.append("kill")

    monkeypatch.setattr(
        browser_controller.subprocess, "run",
        lambda command, **_: calls.append(command),
    )
    monkeypatch.setattr(browser_controller.os, "name", "nt")

    ControllerState._kill_session(Process())

    assert calls == [["taskkill", "/F", "/T", "/PID", "4321"], "kill"]


def test_engine_lets_the_viewer_finish_before_closing_it(tmp_path):
    script, marker = fake_session(tmp_path)
    stop_file = tmp_path / "stop"
    viewer = subprocess.Popen(
        [sys.executable, str(script), "viewer", str(stop_file), str(marker), str(BACKEND)])
    try:
        assert wait_for(marker.with_suffix(".started").exists)

        emulator.stop_viewer(viewer, stop_file)

        assert viewer.returncode == 0
        assert marker.read_text() == "finalized"
    finally:
        if viewer.poll() is None:
            viewer.kill()
            viewer.wait()


def test_controller_stop_ends_the_engine_and_a_finalized_viewer(tmp_path, monkeypatch):
    script, marker = fake_session(tmp_path)
    stop_files = []

    def fake_command(config, viewer_port, network_state=None, stop_file=None):
        stop_files.append(stop_file)
        return [sys.executable, str(script), "engine", str(stop_file), str(marker), str(BACKEND)]

    monkeypatch.setattr(browser_controller, "STOP_FILE_SESSIONS", True)
    monkeypatch.setattr(browser_controller, "build_emulator_command", fake_command)
    state = ControllerState(0)
    try:
        state.start(SimpleNamespace(interface=None))
        assert wait_for(marker.with_suffix(".started").exists)
        assert stop_files[0] is not None and not stop_files[0].exists()

        state.stop()

        assert wait_for(lambda: not state.status()["running"])
        # The fake engine exits 0 only if its viewer ended by itself.
        assert state.status()["exit_code"] == 0
        assert marker.read_text() == "finalized"
        assert not stop_files[0].exists()
    finally:
        state.close()
