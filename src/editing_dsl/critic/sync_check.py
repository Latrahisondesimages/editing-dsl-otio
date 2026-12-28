"""How far each caption of the finished file stands from the words it writes down.

The sound under a caption is cut out of the source and looked for in the finished file;
where it really plays, against where the caption comes up, is the error. It finds what a
wrong cut, a padded clip or a rounded frame adds up to, not a caption timed wrongly in the
source (render/caption_sync.py listens for that).
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import fftconvolve

from editing_dsl.schema import EditProject

SR = 8000
SURE = 0.5          # how alike the two sounds must be to count
LATE_SEC = 0.12     # an error people notice
LOOK_SEC = 1.5


def _sound(path: Path, start: float = 0.0, length: float | None = None) -> np.ndarray:
    cut = ["-ss", f"{max(0.0, start):.3f}", *(["-t", f"{length:.3f}"] if length else [])]
    raw = subprocess.run(["ffmpeg", "-v", "error", *cut, "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def offsets(project: EditProject, video: Path) -> list[tuple[float, float, str]]:
    """[(second of the video, seconds the voice is later than its caption, text)] for every line that could be placed."""
    paths = {s.source_id: Path(s.path) for s in project.sources}
    done, at, out = _sound(video), 0.0, []
    for sc in project.scenes:
        src = _sound(paths[sc.active_source_id], sc.source_in, sc.duration + 1.0)
        for c in sc.captions:
            if c.kind in ("meta", "tsukkomi"):
                continue
            # A stretch that a cut runs through does not exist in one piece.
            stop = min([j.start for j in sc.jump_cuts if j.start > c.start], default=sc.duration)
            n = int(min(1.5, c.end - c.start, stop - c.start) * SR)
            t = at + sc.map_time(c.start)
            q = src[int(c.start * SR):int(c.start * SR) + n]
            lo = max(0, int((t - LOOK_SEC) * SR))
            w = done[lo:int((t + LOOK_SEC) * SR) + n]
            if n < 0.4 * SR or len(q) < n or len(w) <= n or q.std() < 1e-3:
                continue
            power = np.convolve(w ** 2, np.ones(n, np.float32), "valid")
            like = fftconvolve(w, q[::-1], "valid") / np.sqrt(np.maximum(power, 1e-9) * (q ** 2).sum())
            i = int(like.argmax())
            if like[i] > SURE:
                out.append((round(t, 2), round((lo + i) / SR - t, 3), c.text))
        at += sc.output_duration
    return out


def check(project: EditProject, video: Path) -> dict[str, Any]:
    got = offsets(project, video)
    off = [g for g in got if abs(g[1]) > LATE_SEC]
    return {"lines": len(got), "middle": round(float(np.median([g[1] for g in got])), 3) if got else None, "off": off}
