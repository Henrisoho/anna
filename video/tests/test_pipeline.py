import cv2
import numpy as np
import pytest

from reelkit.analyze import analyze, find_accents, find_beats, transcribe
from reelkit.camcorder import Camcorder
from reelkit.media import extract_audio, filmed_at, probe, run
from reelkit.plan import cuts_on_hits, make_plan
from reelkit.render import render
from reelkit.style import build_style


def click_track(path, seconds, bpm=120):
    import soundfile
    sr = 22050
    y = np.zeros(int(sr * seconds), np.float32)
    t = np.arange(int(sr * 0.05)) / sr
    click = np.sin(2 * np.pi * 1000 * t) * np.exp(-t * 60)
    for b in np.arange(0, seconds - 0.1, 60 / bpm):
        i = int(b * sr)
        y[i:i + len(click)] += click * 0.8
    soundfile.write(path, y, sr)


@pytest.fixture(scope="module")
def media_dir(tmp_path_factory):
    """A reference with hard cuts every second on a 120 bpm track, and two raw clips, one of them silent."""
    d = tmp_path_factory.mktemp("media")
    click_track(d / "music.wav", 8)
    sources = ["testsrc2", "smptebars", "mandelbrot", "rgbtestsrc", "testsrc", "yuvtestsrc"]
    inputs = [x for s in sources for x in ("-f", "lavfi", "-t", "1", "-i", f"{s}=s=360x640:r=30")]
    joined = "".join(f"[{i}:v]format=yuv420p,setsar=1[v{i}];" for i in range(6))
    joined += "".join(f"[v{i}]" for i in range(6)) + "concat=n=6:v=1[v]"
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-i", d / "music.wav", "-filter_complex", joined,
         "-map", "[v]", "-map", "6:a", "-shortest", d / "ref.mp4"])
    run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=5", "-pix_fmt", "yuv420p", d / "a.mp4"])
    run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "mandelbrot=s=360x640:r=30", "-f", "lavfi", "-i", "sine=440",
         "-t", "5", "-pix_fmt", "yuv420p", d / "b.mp4"])
    return d


def test_finds_cuts_and_beats(media_dir):
    r = analyze(media_dir / "ref.mp4", speech=False)
    assert [s["start"] for s in r["shots"]] == pytest.approx([0, 1, 2, 3, 4, 5], abs=0.05)
    assert r["tempo"] == pytest.approx(120, rel=0.05)
    assert r["cuts_on_beat"] >= 0.8


def test_montage_end_to_end(media_dir, tmp_path):
    style = build_style("t", [analyze(media_dir / "ref.mp4", speech=False)])
    assert (style["mode"], style["width"], style["height"]) == ("montage", 1080, 1920)
    style.update(width=360, height=640, zoom_per_s=0.05, look="handicam")
    clips = [{**analyze(media_dir / n, speech=False), "path": str(media_dir / n), "words": []} for n in ("a.mp4", "b.mp4")]
    _, beats = find_beats(extract_audio(media_dir / "music.wav", tmp_path / "m.wav"))
    plan = make_plan(clips, style, str(media_dir / "music.wav"), beats, duration=6)
    assert {s["src"] for s in plan["segments"]} == {c["path"] for c in clips}
    grid = beats + [(a + b) / 2 for a, b in zip(beats, beats[1:])]
    for s in plan["segments"][1:]:
        assert min(abs(s["at"] / 30 - b) for b in grid) < 0.04
    info = probe(render(plan, tmp_path / "out.mp4"))
    assert (info["width"], info["height"], info["has_audio"]) == (360, 640, True)
    assert info["duration"] == pytest.approx(6, abs=0.4)


def words(*times):
    return [{"text": f"w{i}", "start": a, "end": b} for i, (a, b) in enumerate(times)]


def test_talking_clip_drops_pause_and_keeps_words(media_dir, tmp_path):
    w = words((0.5, 0.8), (0.9, 1.3), (1.4, 1.8), (3.5, 3.9), (4.0, 4.4))
    clip = {"path": str(media_dir / "b.mp4"), "duration": 5.0, "colour": None, "words": w}
    style = {**build_style("t", [analyze(media_dir / "ref.mp4", speech=False)]),
             "width": 360, "height": 640, "mode": "talking"}
    plan = make_plan([clip], style, duration=10)
    assert [x["text"] for x in plan["words"]] == ["w0", "w1", "w2", "w3", "w4"]
    length = sum(s["frames"] for s in plan["segments"]) / 30
    assert length < 3
    out = render(plan, tmp_path / "talk.mp4")
    assert probe(out)["duration"] == pytest.approx(length, abs=0.1)
    # Captions: the caption band must differ from a render without them.
    plan["captions"]["enabled"] = False
    bare = render(plan, tmp_path / "bare.mp4")

    def frame(p):
        cap = cv2.VideoCapture(str(p))
        cap.set(cv2.CAP_PROP_POS_FRAMES, 10)
        return cap.read()[1].astype(int)
    diff = np.abs(frame(out) - frame(bare)).max(axis=(1, 2))
    assert diff[430:490].max() > 100
    assert diff[:300].max() < 60


@pytest.mark.parametrize("look", [None, "handicam"])
def test_cuts_land_on_the_planned_frame(tmp_path, look):
    """Shots alternate dark and light, so every cut in the finished file can be read back exactly."""
    for name, shade in (("d", "black"), ("l", "white")):
        run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={shade}:s=320x180:r=30", "-f", "lavfi", "-i",
             "sine=300", "-t", "3", "-pix_fmt", "yuv420p", tmp_path / f"{name}.mp4"])
    segments, at = [], 0
    for i, n in enumerate([11, 17, 10, 13, 23, 11, 19, 14, 10, 17, 11, 13, 29, 10, 11, 16, 13, 10, 19, 25]):
        segments.append({"src": str(tmp_path / f"{'dl'[i % 2]}.mp4"), "start": 0.2, "frames": n, "at": at,
                         "zoom_per_s": 0, "colour": None})
        at += n
    plan = {"width": 180, "height": 320, "fps": 30, "music": None, "colour": None, "colour_strength": 0,
            "captions": {"enabled": False}, "words": [], "segments": segments, "look": look}
    cap, light = cv2.VideoCapture(str(render(plan, tmp_path / "o.mp4"))), []
    while (got := cap.read())[0]:
        light.append(got[1].mean())
    assert len(light) == at
    # The camcorder's auto exposure turns a blank white frame grey, so split halfway between dark and light.
    assert max(light) - min(light) > 60
    light = [x > (max(light) + min(light)) / 2 for x in light]
    assert [i for i in range(1, at) if light[i] != light[i - 1]] == [s["at"] for s in segments[1:]]


def test_no_clips_is_an_error():
    with pytest.raises(ValueError):
        make_plan([], {})


def test_transcribes_real_speech(tmp_path):
    wav = tmp_path / "s.wav"
    run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "flite=text='I find the best moments every week.':voice=slt",
         "-ar", "22050", wav])
    got = " ".join(w["text"] for w in transcribe(wav)["words"]).lower()
    assert "best moments" in got


def test_black_bars_do_not_count_as_picture(media_dir, tmp_path):
    run(["ffmpeg", "-v", "error", "-i", media_dir / "a.mp4", "-vf", "scale=360:-2,pad=360:640:0:(oh-ih)/2",
         tmp_path / "bars.mp4"])
    assert analyze(tmp_path / "bars.mp4", speech=False)["aspect"] == pytest.approx(16 / 9, rel=0.05)


def test_montage_uses_every_clip_once_in_order():
    clips = [{"path": f"{i}.mp4", "duration": 4.0, "colour": None, "words": [],
              "moments": [[t / 5, float(t == 10)] for t in range(20)]} for i in range(9)]
    style = {"name": "t", "fps": 30, "width": 1080, "height": 1920, "duration": 5, "mode": "montage", "zoom_per_s": 0,
             "shot_lengths": [0.4, 0.5], "colour": None, "colour_strength": 0, "captions": {}}
    beats = [i * 0.46 for i in range(60)]
    segments = make_plan(clips, style, "m.mp3", beats)["segments"]
    assert [s["src"] for s in segments] == [c["path"] for c in clips]
    assert all(s["start"] <= 2.0 <= s["start"] + s["frames"] / 30 for s in segments)  # the best moment is in shot
    assert segments[-1]["frames"] >= 27
    longer = make_plan(clips, style, "m.mp3", beats, duration=12)["segments"]
    order = [int(s["src"][0]) for s in longer]
    assert order == sorted(order) and set(order) == set(range(9))


def test_filming_time():
    phone = {"creation_time": "2026-12-20T18:00:00Z", "com.apple.quicktime.creationdate": "2026-12-20T09:59:00-0800"}
    assert filmed_at("x.mov", phone) == filmed_at("20261220_175900.mp4", {})
    assert filmed_at("x.mp4", {"creation_time": "1970-01-01T00:00:00Z"}) is None


def test_cuts_follow_uneven_hits(tmp_path):
    import soundfile
    hits, sr = [0.5, 0.86, 1.4, 1.95, 2.3, 3.0, 3.5, 4.1], 22050
    y, t = np.zeros(sr * 5, np.float32), np.arange(2000) / sr
    for h in hits:
        y[int(h * sr):int(h * sr) + 2000] += np.sin(2 * np.pi * 70 * t) * np.exp(-t * 25)
    soundfile.write(tmp_path / "k.wav", y, sr)
    accents = find_accents(tmp_path / "k.wav")
    cuts = cuts_on_hits(accents, [0.5], 6, last=0.8)
    assert len(cuts) == 7
    assert all(min(abs(c - h) for h in hits) < 0.03 for c in cuts[1:])


def test_camcorder_keeps_white_neutral_and_does_not_wash_out():
    camera = Camcorder()
    ramp = np.repeat(np.linspace(0, 65535, 640)[None, :, None], 360, 0).repeat(3, 2).astype(np.uint16)
    out = camera(ramp, hdr=True).astype(int)
    assert np.ptp(out[180, 20:-20], axis=1).max() <= 4  # grey in, grey out
    assert (np.diff(out[180, 20:-20:20, 1]) >= -2).all()  # brighter light never comes out darker
    assert out.mean() < 0.45 * 255 and (out > 250).mean() < 0.12
    gain = camera.gain
    camera(ramp // 2, hdr=True)
    assert camera.gain == gain  # exposure holds for the whole shot
