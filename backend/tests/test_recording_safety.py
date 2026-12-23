import os
import signal
import subprocess

import cv2
import numpy as np
import pytest

from browser_controller import ControllerState, desktop_owner_alive
from live_viewer.recording import EchogramImageRecordingState, RecordingState


@pytest.mark.parametrize("video,frames", [(True, False), (False, True), (True, True)])
def test_recording_formats_control_encoder_and_frames_only_lifecycle(tmp_path, monkeypatch, video, frames):
    writes = []
    class Writer:
        def write(self, frame):
            writes.append(frame.copy())
        def release(self):
            writes.append("closed")
    opened = []
    def open_writer(*args):
        opened.append(args)
        return Writer()
    monkeypatch.setattr("live_viewer.recording.make_video_writer", open_writer)
    state = RecordingState(tmp_path / "sonar.mp4", 20, "sonar")
    state.set_formats(video, frames)
    state.toggle_requested()
    assert state.record(np.zeros((2, 3, 3), np.uint8)) is None
    assert state.active
    assert state.elapsed_seconds() is not None
    assert bool(opened) is video
    assert state.frames_enabled is frames
    with pytest.raises(ValueError, match="Stop sonar"):
        state.set_formats(True, True)
    state.toggle_requested()
    assert not state.active and not state.requested
    assert ("closed" in [item for item in writes if isinstance(item, str)]) is video
    state.set_formats(True, True)
    with pytest.raises(ValueError, match="Select video"):
        state.set_formats(False, False)
    with pytest.raises(ValueError):
        state.set_formats("false", True)


@pytest.mark.parametrize("budget,columns", [(18, 8192), (1024, 3)])
def test_echogram_segments_preserve_every_column_and_bound_memory(tmp_path, budget, columns):
    state = EchogramImageRecordingState(
        tmp_path / "echogram.png", max_buffer_bytes=budget, max_columns=columns,
    )
    state.toggle_requested()
    expected = []
    for i in range(14):
        frame = np.full((2, 5, 3), i, dtype=np.uint8)
        expected.append(frame[:, -1:, :].copy())
        assert state.record(frame) is None
        assert state.buffered_bytes <= budget
        assert len(state.columns) <= columns
        assert state.active and state.requested
    assert state.toggle_requested() is None
    paths = [tmp_path / "echogram.png", *sorted(tmp_path.glob("echogram_*.png"))]
    actual = np.concatenate([cv2.imread(str(path)) for path in paths], axis=1)
    np.testing.assert_array_equal(actual, np.concatenate(expected, axis=1))
    assert state.columns is None and state.buffered_bytes == 0
    assert state.autosaved_clips > 0


def test_autosave_rollover_keeps_the_recording_start_and_counts_clips(tmp_path, monkeypatch):
    from live_viewer import recording as recording_module
    from live_viewer.recording import RecordingState

    clock = [1000.0]
    monkeypatch.setattr(recording_module.time, "time", lambda: clock[0])
    state = RecordingState(tmp_path / "sonar.mp4", 20.0, "raw video", video_enabled=False,
                           frames_root=tmp_path / "frames", auto_segment_seconds=30.0)
    state.sync((2, 3))
    assert (state.clip_index, state.segment_started_at, state.run_started_at) == (1, 1000.0, 1000.0)

    clock[0] = 1031.0
    state.sync((2, 3))
    # The second clip times itself from its own start; the recording as a
    # whole still counts from the first clip.
    assert (state.clip_index, state.segment_started_at, state.run_started_at) == (2, 1031.0, 1000.0)

    state.finish()
    clock[0] = 1100.0
    state.requested = True
    state.sync((2, 3))
    # A recording started afresh is timed from its own first clip.
    assert (state.clip_index, state.segment_started_at, state.run_started_at) == (3, 1100.0, 1100.0)
    state.finish()


def test_echogram_splits_keep_the_recording_start(tmp_path, monkeypatch):
    from live_viewer import recording as recording_module

    clock = [2000.0]
    monkeypatch.setattr(recording_module.time, "time", lambda: clock[0])
    state = EchogramImageRecordingState(tmp_path / "echogram.png", max_columns=2,
                                        auto_segment_seconds=30.0)
    frame = np.zeros((2, 5, 3), dtype=np.uint8)
    assert state.record(frame) is None
    assert (state.clip_index, state.run_started_at) == (1, 2000.0)

    clock[0] = 2010.0
    assert state.record(frame) is None
    assert state.record(frame) is None
    # Reaching the size limit starts a new clip of the same recording.
    assert (state.clip_index, state.segment_started_at, state.run_started_at) == (2, 2010.0, 2000.0)

    clock[0] = 2041.0
    assert state.record(frame) is None
    # So does the autosave interval.
    assert (state.clip_index, state.segment_started_at, state.run_started_at) == (3, 2041.0, 2000.0)

    state.auto_segment_seconds = None
    assert state.stop() is None
    clock[0] = 2100.0
    state.requested = True
    assert state.record(frame) is None
    assert (state.clip_index, state.run_started_at) == (4, 2100.0)
    assert state.stop() is None


def test_echogram_rollover_write_failure_disables_recording(tmp_path, monkeypatch):
    state = EchogramImageRecordingState(tmp_path / "echogram.png", max_columns=1)
    state.requested = True
    frame = np.zeros((2, 3, 3), dtype=np.uint8)
    assert state.record(frame) is None
    monkeypatch.setattr(cv2, "imwrite", lambda *_: False)
    assert "capture failed" in state.record(frame)
    assert not state.active and not state.requested
    assert state.auto_segment_seconds is None
    assert state.columns is None and state.buffered_bytes == 0
    assert state.record(frame) is None
    assert not state.active


def test_echogram_dimension_change_splits_without_losing_columns(tmp_path):
    state = EchogramImageRecordingState(tmp_path / "echogram.png", requested=True)
    assert state.record(np.full((2, 3, 3), 10, np.uint8)) is None
    assert state.record(np.full((4, 3, 3), 20, np.uint8)) is None
    assert state.stop() is None
    assert cv2.imread(str(tmp_path / "echogram.png")).shape == (2, 1, 3)
    assert cv2.imread(str(tmp_path / "echogram_002.png")).shape == (4, 1, 3)


def test_desktop_lifetime_requires_file_and_live_owner(tmp_path):
    lifetime = tmp_path / "backend.alive"
    lifetime.touch()
    assert desktop_owner_alive(lifetime, os.getpid())
    lifetime.unlink()
    assert not desktop_owner_alive(lifetime, os.getpid())
    assert desktop_owner_alive(None, None)


@pytest.mark.skipif(os.name == "nt", reason="Unix process-group cleanup")
def test_controller_force_cleanup_targets_session_group(monkeypatch):
    state = ControllerState(0)
    class HungProcess:
        pid = 12345
        waits = 0
        def poll(self):
            return None
        def wait(self, timeout=None):
            self.waits += 1
            if self.waits == 1:
                raise subprocess.TimeoutExpired("engine", timeout)
    state._process = HungProcess()
    signals = []
    monkeypatch.setattr(os, "getpgid", lambda pid: pid)
    monkeypatch.setattr(os, "killpg", lambda pid, sig: signals.append((pid, sig)))
    state.close()
    assert signals == [(12345, signal.SIGTERM), (12345, signal.SIGKILL)]
    with pytest.raises(RuntimeError, match="shutting down"):
        state.start(None)


def controller_startup_report(process, stderr_lines, waited, stderr_reader=None):
    """Describe a controller that never reported ready, without its token.

    A controller that is still running is stopped with SIGABRT where that
    exists: started with PYTHONFAULTHANDLER, it then writes every thread's
    stack to stderr, which shows what startup was waiting on.
    """
    import re

    exit_code = process.poll()
    if exit_code is None:
        if os.name == "nt":
            process.kill()
        else:
            process.send_signal(signal.SIGABRT)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
    if stderr_reader is not None:
        stderr_reader.join(timeout=5)
    stderr = re.sub(r"token=[^\s&\"']+", "token=<redacted>", "".join(stderr_lines)[-6000:])
    state = "still running" if exit_code is None else f"exited with code {exit_code}"
    return (f"controller did not report ready within {waited:.1f} s ({state}); "
            f"stderr:\n{stderr or '<empty>'}")


@pytest.mark.parametrize("stop", ["lifetime", pytest.param("sigterm", marks=pytest.mark.skipif(
    os.name == "nt", reason="Windows terminate() does not deliver a catchable SIGTERM"))])
def test_running_controller_exits_cleanly_without_http_shutdown(tmp_path, stop):
    import queue
    import threading
    import sys
    import time
    from pathlib import Path

    lifetime = tmp_path / "backend.alive"
    lifetime.touch()
    started = time.monotonic()
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve().parents[1] / "browser_controller.py"),
         "--port", "0", "--viewer-port", "0", "--recordings-root", str(tmp_path),
         "--desktop-lifetime-file", str(lifetime), "--desktop-parent-pid", str(os.getpid())],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env=dict(os.environ, PYTHONFAULTHANDLER="1"),
    )
    try:
        readiness = queue.Queue()
        threading.Thread(target=lambda: readiness.put(process.stdout.readline()), daemon=True).start()
        # Read stderr as it arrives: an unread pipe that fills would block
        # the controller, and a startup that fails needs its output shown.
        stderr_lines = []
        stderr_reader = threading.Thread(
            target=lambda: stderr_lines.extend(iter(process.stderr.readline, "")), daemon=True)
        stderr_reader.start()
        try:
            ready = readiness.get(timeout=10)
        except queue.Empty:
            ready = ""
        if not ready.startswith("SONAR_CONTROLLER_READY "):
            pytest.fail(controller_startup_report(
                process, stderr_lines, time.monotonic() - started, stderr_reader))
        if stop == "lifetime":
            lifetime.unlink()
        else:
            process.terminate()
        assert process.wait(timeout=10) == 0, "".join(stderr_lines)
        stderr_reader.join(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()
