"""Does the cut say something at a join that no caption says?

A cut that lands a moment late lets in the first syllable of the next, dropped line
("나를 절.."); one that lands early swallows the end of a word. A clipped syllable at the end
of a finished file is hard to hear for a transcriber too, so this listens to the SOURCE, with
a few seconds of what was cut away on both sides, and sees which words the kept stretch lets
in. On 14 slips planted in our first long-form it named 11 (listening to the finished file: 6),
with 8 more places in 37 stretches where nothing had been planted. So it only points at
places to listen to; moving joins on such measurements made more of them bad than good.
"""

from __future__ import annotations

import re
import subprocess
from difflib import SequenceMatcher
from typing import Any, Callable

import numpy as np

from editing_dsl.schema import EditProject, Scene

RATE = 16000
MODEL = "mlx-community/whisper-large-v3-turbo"
NEAR = 0.7      # seconds from a join in which a stray word belongs to that join
SIDE = 3.0      # seconds of the dropped source heard on both sides
MOST = 6        # syllables: anything longer is a whole line without a caption, not a slip

Word = tuple[float, float, str]
Hear = Callable[[np.ndarray], list[Word]]


def _plain(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "", text).lower()


def whisper(x: np.ndarray) -> list[Word]:
    import mlx_whisper

    r = mlx_whisper.transcribe(x, path_or_hf_repo=MODEL, language="ko", word_timestamps=True,
                               condition_on_previous_text=False)
    return [(float(w["start"]), float(w["end"]), w["word"]) for s in r["segments"] for w in s.get("words", [])]


def pieces(sc: Scene) -> list[tuple[float, float]]:
    """The stretches of a scene that play, in scene seconds."""
    out, t = [], 0.0
    for a, b in [*((j.start, j.end) for j in sorted(sc.jump_cuts, key=lambda j: j.start)), (sc.duration, sc.duration)]:
        if a - t > 0.2:
            out.append((t, a))
        t = max(t, b)
    return out


def stray(words: list[Word], captions: str, at: list[float]) -> list[tuple[float, str]]:
    """[(join, what is heard there and written nowhere)]."""
    text, owner = "", []
    for n, w in enumerate(words):
        p = _plain(w[2])
        text += p
        owner += [n] * len(p)
    said = _plain(captions)
    if not text or not said:
        return []
    extra: dict[int, int] = {}
    for op, a, b, _, _ in SequenceMatcher(None, text, said, autojunk=False).get_opcodes():
        # "replace" is a word heard differently; only what has no counterpart is a slip.
        if op == "delete":
            for n in owner[a:b]:
                extra[n] = extra.get(n, 0) + 1
    out: dict[float, str] = {}
    for n, k in sorted(extra.items()):
        s, e, word = words[n]
        if k < len(_plain(word)):
            continue  # part of a word: spelling, not a slip
        join = min(at, key=lambda t: min(abs(t - s), abs(t - e)))
        if min(abs(join - s), abs(join - e)) <= NEAR:
            out[join] = (out.get(join, "") + " " + word.strip()).strip()
    return [(t, w) for t, w in out.items() if len(_plain(w)) <= MOST]


def let_in(words: list[Word], captions: list[tuple[float, float, str]], a: float, b: float) -> list[tuple[float, str]]:
    """What the stretch [a, b) lets in at its ends. ``words`` were heard in the uncut source; all in the same seconds."""
    inside = [w for w in words if a - 0.05 < (w[0] + w[1]) / 2 < b]
    said = " ".join(text for s, e, text in captions if s < b + 0.3 and e > a - 0.3)
    return stray(inside, said, [a, b])


def check(project: EditProject, hear: Hear = whisper) -> list[dict[str, Any]]:
    """[{"t": second of the video, "heard": words}] for every join that lets in something unwritten."""
    paths = {s.source_id: s.path for s in project.sources}
    at, out = 0.0, []
    for sc in project.scenes:
        caps = [(c.start, c.end, c.text) for c in sorted(sc.captions, key=lambda c: c.start) if c.kind != "meta"]
        for a, b in pieces(sc) if caps else []:
            start = max(0.0, sc.source_in + a - SIDE)
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{sc.source_in + b + SIDE - start:.3f}",
                                  "-i", paths[sc.active_source_id], "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                                 capture_output=True, check=True).stdout
            move = start - sc.source_in
            words = [(s + move, e + move, w) for s, e, w in hear(np.frombuffer(raw, np.float32))]
            out += [{"t": round(at + sc.map_time(min(t, sc.duration)), 1), "heard": w} for t, w in let_in(words, caps, a, b)]
        at += sc.output_duration
    return out
