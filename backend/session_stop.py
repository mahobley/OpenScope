"""Stop request for an engine and viewer that cannot be signalled.

Windows has no signal a child process can catch. Terminating the engine there
ends it at once, so it never closes the viewer it started, and the viewer
never finalizes a recording. The controller creates a file instead; the engine
and the viewer each watch for it and then stop as SIGTERM stops them elsewhere.
"""

from __future__ import annotations

import os
from pathlib import Path
import threading


def watch_stop_file(path: Path, stop: threading.Event,
                    interval: float = 0.2) -> threading.Thread:
    """Set ``stop`` once ``path`` exists. The watcher ends when ``stop`` is set."""

    def watch() -> None:
        while not stop.wait(interval):
            if os.path.exists(path):
                stop.set()

    watcher = threading.Thread(target=watch, name="stop-file", daemon=True)
    watcher.start()
    return watcher
