"""Turn clips plus a style into an edit list (plain JSON that can be edited by hand before rendering)."""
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


def cuts_on_hits(accents, lengths, count, last=1.0, first=0.0):
    """Pick `count` shots whose cuts fall on strong hits while keeping to the wanted lengths.

    Returns count + 1 times. Dynamic programming, so one tempting hit does not wreck the rhythm after it.
    """
    want = [w for w, _ in zip(cycle(lengths), range(count - 1))] + [last]
    times = [first] + [t for t, _ in accents if t > first + 0.2]
    power = [0.0] + [s for t, s in accents if t > first + 0.2]
    best = [{0: (0.0, None)}]
    for w in want:
        row = {}
        for j, (score, _) in best[-1].items():
            for k in range(j + 1, len(times)):
                gap = times[k] - times[j]
                if gap > 1.7 * w:
                    break
                if gap < 0.6 * w:
                    continue
                total = score + power[k] - 2 * (gap / w - 1) ** 2
                if k not in row or total > row[k][0]:
                    row[k] = (total, j)
        if not row:
            raise ValueError("the music is too short or too sparse for this many shots")
        best.append(row)
    k = max(best[-1], key=lambda x: best[-1][x][0])
    path = [k]
    for row in reversed(best[1:]):
        k = row[k][1]
        path.append(k)
    return [times[k] for k in reversed(path)]


def plan_shots(shots, clips, style, music, accents, music_start=0.0):
    """Edit list from hand-picked shots: [{"clip": name part, "t": seconds at mid-shot, "cx": 0 to 1}].

    An optional "gamma" above 1 brightens a dark shot.

    cx is where the subject sits across the source frame; the crop is centred on it as far as it can go.
    """
    fps = style["fps"]
    typical = sorted(style["shot_lengths"])
    low, high = typical[len(typical) // 4], typical[len(typical) * 3 // 4]
    lengths = [min(max(x, low), high) for x in style["shot_lengths"]]
    cuts = cuts_on_hits(accents, lengths, len(shots))
    frames = [round(c * fps) for c in cuts]
    segments = []
    for i, shot in enumerate(shots):
        clip = next(c for c in clips if shot["clip"] in c["path"])
        n = frames[i + 1] - frames[i]
        start = min(max(shot["t"] - n / fps / 2, 0), max(clip["duration"] - n / fps - 0.05, 0))
        width = min(1.0, style["width"] / style["height"] / clip["aspect"])
        x = (shot.get("cx", 0.5) - width / 2) / (1 - width) if width < 1 else 0.5
        segments.append({"src": clip["path"], "start": round(start, 3), "frames": n, "at": frames[i],
                         "zoom_per_s": style["zoom_per_s"], "colour": clip["colour"],
                         "x": round(min(max(x, 0), 1), 3), "y": 0.5, "gamma": shot.get("gamma", 1)})
    return {"style": style["name"], "width": style["width"], "height": style["height"], "fps": fps,
            "music": music, "music_start": round(music_start, 3), "colour": style["colour"],
            "colour_strength": style["colour_strength"], "captions": style["captions"], "look": style.get("look"),
            "segments": segments, "words": []}


def best_start(clip, seconds, used=()):
    """Start of the strongest window of this length that does not overlap footage already used."""
    options = []
    last = max(0.0, clip["duration"] - seconds)
    scores = clip.get("moments") or []
    for t, _ in scores or [(0.0, 0)]:
        t = min(t, last)
        if any(t < b and t + seconds > a for a, b in used):
            continue
        inside = [s for x, s in scores if t <= x <= t + seconds]
        edge = 0.15 if len(scores) > 10 and (t < 0.4 or t > last - 0.4) else 0  # starting and stopping the camera
        options.append((sum(inside) / len(inside) - edge if inside else 0, -t))
    return -max(options)[1] if options else None


def montage(clips, style, beats, duration):
    """Every clip in filming order, cut on beats and half beats. Yields (clip, start, first frame, frames)."""
    fps, base = style["fps"], style["shot_lengths"] or [0.5]
    grid = sorted({*beats, *((a + b) / 2 for a, b in zip(beats, beats[1:]))}) if len(beats) > 1 else []
    cuts, lengths = [0.0], cycle([min(max(x, 0.25), 1.2) for x in base])
    needed = len(clips) + 1
    while (len(cuts) < needed) if duration is None else (cuts[-1] < duration - 0.2):
        want = cuts[-1] + next(lengths)
        later = [g for g in grid if g > cuts[-1] + 0.2]
        if grid and not later:
            break  # out of music
        cuts.append(min(later, key=lambda g: abs(g - want)) if later else want)
    if duration is None and len(cuts) > 2:  # hold the last shot, as the references do
        later = [g for g in beats if g >= cuts[-2] + 0.9]
        cuts[-1] = later[0] if later else max(cuts[-1], cuts[-2] + (0 if grid else 1.0))
    count = len(cuts) - 1
    if count < len(clips):
        order = [clips[i * len(clips) // count] for i in range(count)]
    else:  # more shots than clips: longer clips get the extra ones, and filming order is kept
        shots = [1] * len(clips)
        for _ in range(count - len(clips)):
            i = max(range(len(clips)), key=lambda j: clips[j]["duration"] / (shots[j] + 1))
            shots[i] += 1
        order = [c for c, n in zip(clips, shots) for _ in range(n)]
    frames = [round(c * fps) for c in cuts]
    i = 0
    while i < count:
        n = sum(1 for c in order[i:] if c is order[i])
        used, picks = [], []
        for k in range(i, i + n):
            seconds = (frames[k + 1] - frames[k]) / fps
            start = best_start(order[i], seconds, used)
            if start is None:  # nothing unused left in this clip, so repeat its best moment
                start = best_start(order[i], seconds)
            used.append((start, start + seconds))
            picks.append(start)
        for k, start in zip(range(i, i + n), sorted(picks)):
            yield order[k], start, frames[k], frames[k + 1] - frames[k]
        i += n


def make_plan(clips, style, music=None, beats=(), duration=None, music_start=0.0):
    """clips: list of dicts with path, duration, colour, words."""
    if not clips:
        raise ValueError("no clips to edit")
    fps, target = style["fps"], duration or style["duration"]
    lengths = cycle([max(0.2, x) for x in style["shot_lengths"]] or [1.5])
    segments, at = [], 0  # `at` counts output frames, so rounding never accumulates

    def add(clip, start, frames):
        nonlocal at
        if start + frames / fps > clip["duration"] + 0.1:
            print(f"WARNING: {clip['path']} is shorter than its shot at {at / fps:.1f}s, so its last frame will freeze")
        segments.append({"src": clip["path"], "start": round(start, 3), "frames": frames, "at": at,
                         "zoom_per_s": style["zoom_per_s"], "colour": clip["colour"], "x": 0.5, "y": 0.5})
        at += frames

    talking = [c for c in clips if c["words"]]
    if talking and not music and style["mode"] == "talking":
        for clip in talking:
            for run in speech_runs(clip["words"], clip["duration"]):
                for a, b in split_run(run, clip["words"], next(lengths)):
                    if at / fps < target:
                        add(clip, a, max(1, round((b - a) * fps)))
    else:
        for clip, start, first, frames in montage(clips, style, list(beats), duration):
            assert first == at
            add(clip, start, frames)
    return {"style": style["name"], "width": style["width"], "height": style["height"], "fps": fps,
            "music": music, "music_start": round(music_start, 3), "colour": style["colour"], "colour_strength": style["colour_strength"],
            "captions": style["captions"], "look": style.get("look"), "segments": segments,
            "words": [] if music or style["mode"] != "talking" else place_words(segments, clips, fps)}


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
