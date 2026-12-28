"""Measure how a video is edited: cuts, beats, colour, camera motion, speech."""
import tempfile
from pathlib import Path

import cv2
import numpy as np

from .media import extract_audio, probe

BEAT_TOLERANCE = 0.08  # seconds between a cut and a beat for it to count as "on the beat"


def find_shots(path, duration):
    from scenedetect import AdaptiveDetector, detect
    scenes = detect(str(path), AdaptiveDetector(min_scene_len=5))
    if not scenes:
        return [(0.0, duration)]
    return [(s.seconds, e.seconds) for s, e in scenes]


def find_beats(wav):
    import librosa
    y, sr = librosa.load(wav, sr=None)
    if len(y) == 0 or float(np.abs(y).max()) < 1e-3:
        return None, []
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    return float(np.atleast_1d(tempo)[0]), [float(b) for b in beats]


def transcribe(wav, model="small"):
    import librosa
    from faster_whisper import WhisperModel
    # Pass samples, not a path: faster-whisper 1.2.1's own loader fails with PyAV 19.
    audio, _ = librosa.load(wav, sr=16000)
    segments, info = WhisperModel(model, device="cpu", compute_type="int8").transcribe(
        audio, word_timestamps=True, vad_filter=True)
    words = [{"text": w.word.strip(), "start": float(w.start), "end": float(w.end)}
             for s in segments for w in (s.words or [])]
    return {"language": info.language, "words": words}


def sample_frames(path, times, width=270):
    cap = cv2.VideoCapture(str(path))
    try:
        for t in times:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if ok:
                yield t, cv2.resize(frame, (width, max(2, int(frame.shape[0] * width / frame.shape[1]))))
    finally:
        cap.release()


def colour(frames):
    """Mean and spread per channel in Lab (0-255 OpenCV scale), the inputs for a colour match."""
    if not frames:
        return None
    lab = np.concatenate([cv2.cvtColor(f, cv2.COLOR_BGR2LAB).reshape(-1, 3) for f in frames]).astype(np.float32)
    return {"mean": lab.mean(0).round(2).tolist(), "std": lab.std(0).round(2).tolist()}


def zoom_rate(a, b, seconds):
    """Scale change per second between two frames of one shot; 0.05 is a 5 percent push-in each second."""
    ga, gb = (cv2.cvtColor(x, cv2.COLOR_BGR2GRAY) for x in (a, b))
    pts = cv2.goodFeaturesToTrack(ga, 200, 0.01, 7)
    if pts is None or len(pts) < 12 or seconds <= 0:
        return None
    moved, ok, _ = cv2.calcOpticalFlowPyrLK(ga, gb, pts, None)
    ok = ok.ravel() == 1
    if ok.sum() < 12:
        return None
    m, inliers = cv2.estimateAffinePartial2D(pts[ok], moved[ok])
    if m is None or inliers.mean() < 0.5:
        return None
    return float((np.hypot(m[0, 0], m[1, 0]) - 1) / seconds)


def analyze(path, whisper_model="small", speech=True):
    path = Path(path)
    meta = probe(path)
    shots = find_shots(path, meta["duration"])
    tempo, beats, transcript = None, [], {"language": None, "words": []}
    if meta["has_audio"]:
        with tempfile.TemporaryDirectory() as tmp:
            wav = extract_audio(path, Path(tmp) / "a.wav")
            tempo, beats = find_beats(wav)
            if speech:
                transcript = transcribe(wav, whisper_model)

    frames, shot_info = [], []
    for start, end in shots:
        length = end - start
        got = list(sample_frames(path, [start + length * 0.25, start + length * 0.6]))
        frames += [f for _, f in got]
        zoom = zoom_rate(got[0][1], got[1][1], got[1][0] - got[0][0]) if len(got) == 2 else None
        shot_info.append({"start": round(start, 3), "end": round(end, 3), "zoom_per_s": zoom})

    cuts = [s for s, _ in shots[1:]]
    on_beat = None
    if cuts and beats:
        on_beat = float(np.mean([min(abs(c - b) for b in beats) <= BEAT_TOLERANCE for c in cuts]))
    return {"file": path.name, **meta, "shots": shot_info, "tempo": tempo, "beats": beats,
            "cuts_on_beat": on_beat, "colour": colour(frames), "transcript": transcript}
