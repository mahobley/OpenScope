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


def test_campaign_accepts_50227_reopens_only_in_a_clean_sustained_hold(monkeypatch):
    import sys
    import zoneinfo

    # Windows CI has neither fcntl nor a time zone database; loading the
    # runner for its verdict helpers must need neither.
    monkeypatch.setitem(sys.modules, "fcntl", None)

    def no_zones(_key):
        raise zoneinfo.ZoneInfoNotFoundError("no time zone database")

    monkeypatch.setattr(zoneinfo, "ZoneInfo", no_zones)
    script = Path(__file__).resolve().parents[2] / "tests/hardware/gls10_campaign.py"
    issues = runpy.run_path(str(script))["initialization_issues"]
    once = Counter({"50900": 1, "50224": 1, "50227": 1})
    reopened = Counter({"50900": 1, "50224": 1, "50227": 10})
    assert not issues(once, False) and not issues(once, True)
    # Overnight bench: the five-minute hold saw 50227 initialize 10 times.
    assert not issues(reopened, True)
    assert issues(reopened, False) == [
        "Expected one initialization on each control channel, "
        "got {'50900': 1, '50224': 1, '50227': 10}"]
    # The other channels, and a channel that never came up, always fail.
    for counts in ({"50900": 2, "50224": 1, "50227": 10}, {"50900": 1, "50224": 2, "50227": 1},
                   {"50900": 1, "50224": 1}, {"50900": 1, "50224": 1, "50227": 0}):
        assert issues(Counter(counts), True)


def test_runners_pass_the_controller_token_as_one_argument():
    """A random token starts with "-" about once in 64 runs.

    Passed as a separate argument it is read as an option: the controller
    exits with "argument --auth-token: expected one argument" and the bench
    run stops before its first trial.
    """
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    for runner in ("gls10_campaign.py", "gls10_interruptions.py", "gls10_long_run.py"):
        source = (root / "tests/hardware" / runner).read_text()
        assert '"--auth-token",' not in source and '"--auth-token=' in source, runner
    controller = [sys.executable, str(root / "backend/browser_controller.py")]
    accepted = subprocess.run(controller + ["--auth-token=-starts-with-a-dash", "--version"],
                              capture_output=True, text=True, timeout=60)
    assert accepted.returncode == 0, accepted.stderr
