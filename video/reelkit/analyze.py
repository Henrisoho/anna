"""Measure how a video is edited: cuts, beats, colour, camera motion, speech."""
import tempfile
from pathlib import Path

import cv2
import numpy as np

from .media import extract_audio, make_proxy, probe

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


def find_accents(wav):
    """Audible drum hits as (time, strength 0 to 1). Unlike a beat grid this follows syncopated kicks."""
    import librosa
    y, sr = librosa.load(wav, sr=22050)
    hop = 128
    power = np.abs(librosa.stft(y, n_fft=1024, hop_length=hop)) ** 2
    freq = librosa.fft_frequencies(sr=sr, n_fft=1024)

    def flux(band):
        e = power[band].sum(0)
        rise = np.maximum(np.diff(np.log1p(1000 * e / max(e.max(), 1e-9)), prepend=0.0), 0)
        return rise / max(np.percentile(rise, 99), 1e-9)
    env = flux(freq < 120) + 0.5 * flux(freq > 1500)  # kicks first, then claps and hats
    times = librosa.util.peak_pick(env, pre_max=12, post_max=12, pre_avg=30, post_avg=30, delta=0.15, wait=12)
    top = np.percentile(env[times], 90) if len(times) else 1
    return [(float(t * hop / sr), float(min(env[t] / top, 1))) for t in times]


def find_drop(wav):
    """Where the music kicks in: the biggest jump in loudness that is then sustained."""
    import librosa
    y, sr = librosa.load(wav, sr=None)
    rms = librosa.feature.rms(y=y, hop_length=512)[0]
    n = int(sr / 512 * 2)
    if len(rms) < 3 * n:
        return 0.0
    total = np.concatenate([[0], np.cumsum(rms)])
    at = np.arange(n, len(rms) - n)
    jump = (total[at + n] - total[at]) / n - (total[at] - total[at - n]) / n
    return float(at[jump.argmax()] * 512 / sr) if jump.max() > 0.2 * rms.max() else 0.0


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


def picture_box(frames):
    """Rows and columns that hold picture rather than baked-in black bars, as (top, bottom, left, right)."""
    h, w = frames[0].shape[:2]
    peak = np.max([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames], axis=0)
    rows = np.flatnonzero(np.percentile(peak, 90, axis=1) > 30)
    cols = np.flatnonzero(np.percentile(peak, 90, axis=0) > 30)
    if len(rows) < h * 0.2 or len(cols) < w * 0.2:
        return 0, h, 0, w
    return int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1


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


def moments(path, step=0.2):
    """How usable each moment is, sampled every `step` seconds: sharp, exposed, and with something moving."""
    cap, out, last, t = cv2.VideoCapture(str(path)), [], None, 0.0
    fps, i = cap.get(cv2.CAP_PROP_FPS) or 30, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if i / fps >= t:
            g = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 160)).astype(np.float32)
            motion = 0.0 if last is None else float(np.abs(g - last).mean())
            out.append((t, float(cv2.Laplacian(g, cv2.CV_32F).std()), motion, 20 < g.mean() < 235))
            last, t = g, t + step
        i += 1
    cap.release()
    if not out:
        return []
    sharp, move = max(o[1] for o in out) or 1, float(np.median([o[2] for o in out])) or 1
    # Reward movement up to twice the clip's norm; beyond that it is usually the camera being swung away.
    return [[round(a, 2), round((s / sharp + 0.4 * min(m / move, 2) - 0.5 * max(0, m / move - 3)) * (1 if lit else 0.3), 3)]
            for a, s, m, lit in out]


def analyze(path, whisper_model="small", speech=True):
    path = Path(path)
    meta = probe(path)
    with tempfile.TemporaryDirectory() as tmp:
        return _analyze(path, meta, Path(tmp), whisper_model, speech)


def _analyze(path, meta, tmp, whisper_model, speech):
    small = make_proxy(path, tmp / "proxy.mp4", meta["hdr"])
    shots = find_shots(small, meta["duration"])
    tempo, beats, transcript = None, [], {"language": None, "words": []}
    if meta["has_audio"]:
        wav = extract_audio(path, tmp / "a.wav")
        tempo, beats = find_beats(wav)
        if speech:
            transcript = transcribe(wav, whisper_model)

    frames, shot_info = [], []
    for start, end in shots:
        length = end - start
        got = list(sample_frames(small, [start + length * 0.25, start + length * 0.6]))
        frames += [f for _, f in got]
        zoom = zoom_rate(got[0][1], got[1][1], got[1][0] - got[0][0]) if len(got) == 2 else None
        shot_info.append({"start": round(start, 3), "end": round(end, 3), "zoom_per_s": zoom})

    aspect = meta["width"] / meta["height"]
    if frames:
        h, w = frames[0].shape[:2]
        top, bottom, left, right = picture_box(frames)
        aspect *= ((right - left) / w) / ((bottom - top) / h)
        frames = [f[top:bottom, left:right] for f in frames]

    cuts = [s for s, _ in shots[1:]]
    on_beat = None
    if cuts and beats:
        on_beat = float(np.mean([min(abs(c - b) for b in beats) <= BEAT_TOLERANCE for c in cuts]))
    return {"file": path.name, **meta, "shots": shot_info, "tempo": tempo, "beats": beats,
            "cuts_on_beat": on_beat, "aspect": round(aspect, 3), "colour": colour(frames), "moments": moments(small), "transcript": transcript}
