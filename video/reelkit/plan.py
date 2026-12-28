"""Turn clips plus a style into an edit list (plain JSON that can be edited by hand before rendering)."""
import math
from itertools import cycle

PAUSE = 0.45  # silences longer than this are cut out of talking clips
PAD = 0.06


def speech_runs(words, duration):
    """Stretches of continuous speech, as (start, end)."""
    runs = []
    for w in words:
        if runs and w["start"] - runs[-1][1] <= PAUSE:
            runs[-1][1] = max(runs[-1][1], w["end"])
        else:
            runs.append([w["start"], w["end"]])
    return [(max(0.0, a - PAD), min(duration, b + PAD)) for a, b in runs]


def split_run(run, words, length):
    """Cut a run into pieces of about `length`, only ever between words."""
    start, end = run
    ends = [w["end"] for w in words if start < w["end"] < end - 0.3]
    while end - start > length * 1.5:
        options = [e for e in ends if e > start + 0.3]
        if not options:
            break
        cut = min(options, key=lambda e: abs(e - (start + length)))
        yield start, cut
        start = cut
    yield start, end


def snap(t, beats, limit):
    if not beats:
        return t
    near = min(beats, key=lambda b: abs(b - t))
    return near if abs(near - t) <= limit else t


def make_plan(clips, style, music=None, beats=(), duration=None):
    """clips: list of dicts with path, duration, colour, words."""
    if not clips:
        raise ValueError("no clips to edit")
    fps, target = style["fps"], duration or style["duration"]
    lengths = cycle([max(0.2, x) for x in style["shot_lengths"]] or [1.5])
    segments, at = [], 0  # `at` counts output frames, so rounding never accumulates

    def add(clip, start, frames):
        nonlocal at
        segments.append({"src": clip["path"], "start": round(start, 3), "frames": frames, "at": at,
                         "zoom_per_s": style["zoom_per_s"], "colour": clip["colour"]})
        at += frames

    talking = [c for c in clips if c["words"]]
    if talking and not music:
        for clip in talking:
            for run in speech_runs(clip["words"], clip["duration"]):
                for a, b in split_run(run, clip["words"], next(lengths)):
                    if at / fps < target:
                        add(clip, a, max(1, round((b - a) * fps)))
    else:
        snapping = bool(beats) and (style["cuts_on_beat"] is None or style["cuts_on_beat"] >= 0.4)
        used = {id(c): 0.0 for c in clips}
        while at / fps < target - 0.1:
            clip = min(clips, key=lambda c: used[id(c)] / c["duration"])
            length, now = next(lengths), at / fps
            end = now + length
            if snapping:
                end = snap(end, [b for b in beats if b > now + 0.15], max(0.3, length / 2))
            end = min(end, target)
            start = used[id(clip)]
            left = clip["duration"] - start
            if left < 0.2:
                break  # every clip is used up; stop rather than repeat footage
            frames = min(math.floor(left * fps), max(1, round(end * fps) - at))
            add(clip, start, frames)
            used[id(clip)] = start + frames / fps
    return {"style": style["name"], "width": style["width"], "height": style["height"], "fps": fps,
            "music": music, "colour": style["colour"], "colour_strength": style["colour_strength"],
            "captions": style["captions"], "segments": segments,
            "words": [] if music else place_words(segments, clips, fps)}


def place_words(segments, clips, fps):
    """Move word timings from clip time to output time."""
    by_path = {c["path"]: c["words"] for c in clips}
    out = []
    for s in segments:
        begin, stop, offset = s["start"], s["start"] + s["frames"] / fps, s["at"] / fps
        for w in by_path[s["src"]]:
            if begin <= (w["start"] + w["end"]) / 2 < stop:
                out.append({"text": w["text"], "start": round(max(w["start"], begin) - begin + offset, 3),
                            "end": round(min(w["end"], stop) - begin + offset, 3)})
    return out
