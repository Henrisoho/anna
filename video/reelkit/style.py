"""Combine several analyses into one reusable style profile."""
import numpy as np

DEFAULT_CAPTIONS = {"enabled": True, "font": "Inter", "size": 0.045, "colour": "FFFFFF", "outline": 4,
                    "y": 0.72, "words": 3, "uppercase": False}


SIZES = [(1080, 1920), (1080, 1350), (1080, 1080), (1440, 1080), (1920, 1080)]


def build_style(name, analyses):
    lengths = [s["end"] - s["start"] for a in analyses for s in a["shots"]]
    zooms = [s["zoom_per_s"] for a in analyses for s in a["shots"] if s["zoom_per_s"] is not None]
    on_beat = [a["cuts_on_beat"] for a in analyses if a["cuts_on_beat"] is not None]
    tempos = [a["tempo"] for a in analyses if a["tempo"]]
    colours = [a["colour"] for a in analyses if a["colour"]]
    aspect = float(np.median([a["aspect"] for a in analyses]))
    width, height = min(SIZES, key=lambda s: abs(np.log(s[0] / s[1] / aspect)))
    # Lyrics transcribe as speech, so tell a montage by its pace instead.
    talking = [len(a["transcript"]["words"]) / a["duration"] > 1
               and np.median([s["end"] - s["start"] for s in a["shots"]]) > 1.2 for a in analyses]
    return {
        "name": name,
        "sources": [a["file"] for a in analyses],
        "width": width, "height": height, "fps": 30,
        "duration": round(float(np.median([a["duration"] for a in analyses])), 2),
        "shot_lengths": [round(x, 3) for x in lengths],  # in order, so the rhythm survives and not only the average
        "cuts_on_beat": round(float(np.mean(on_beat)), 2) if on_beat else None,
        "tempo": round(float(np.median(tempos)), 1) if tempos else None,
        "zoom_per_s": round(float(np.clip(np.median(zooms), -0.15, 0.15)), 4) if zooms else 0.0,
        "colour": {k: np.mean([c[k] for c in colours], axis=0).round(2).tolist() for k in ("mean", "std")}
        if colours else None,
        "colour_strength": 0.6,
        "mode": "talking" if np.mean(talking) >= 0.5 else "montage",
        "look": None,
        "captions": dict(DEFAULT_CAPTIONS),
        "notes": "",
    }
