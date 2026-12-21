from collections import Counter
from pathlib import Path
import runpy


def test_long_run_requires_recordings_and_confirmed_commands():
    script = Path(__file__).resolve().parents[2] / "tests/hardware/gls10_long_run.py"
    failures = runpy.run_path(str(script))["run_failures"]
    run = dict(ranges=[{"outcome": "pass"}], stalls=[], save_frames=True,
               sizes=Counter({".jpg": 100, ".png": 200, ".mp4": 300}),
               exit_code=0, tracebacks=0, recording_error=None)
    assert not failures(**run)
    for change in (dict(ranges=[{"outcome": "timeout"}]), dict(stalls=[6]),
                   dict(exit_code=1), dict(tracebacks=1), dict(recording_error="disk full")):
        assert failures(**{**run, **change})
    del run["sizes"][".jpg"]
    assert failures(**run) == ["missing JPEG frames"]
    run["save_frames"] = False
    assert not failures(**run)
    run["sizes"].clear()
    assert len(failures(**run)) == 2


def test_unfinished_video_is_not_finalized_output(tmp_path):
    script = Path(__file__).resolve().parents[2] / "tests/hardware/gls10_long_run.py"
    (tmp_path / "clip.inprogress.mp4").write_bytes(b"unfinished")
    counts, sizes = runpy.run_path(str(script))["recorded_files"](tmp_path)
    assert counts[".inprogress"] == 1
    assert sizes[".mp4"] == 0
