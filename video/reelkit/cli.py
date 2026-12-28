"""reelkit fetch | learn | plan | render | edit"""
import argparse
import json
import tempfile
from pathlib import Path

from . import media
from .analyze import analyze, find_beats, find_drop
from .plan import make_plan
from .render import render
from .style import build_style

ROOT = Path(__file__).resolve().parent.parent


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(path)


def learn(a):
    videos = [v for p in a.videos or [ROOT / "references"] for v in media.list_videos(p)]
    if not videos:
        raise SystemExit(f"no videos in {a.videos}")
    results = []
    for v in videos:
        results.append(analyze(v, a.whisper_model))
        sheet = ROOT / "output" / "sheets" / a.name / f"{v.stem}.jpg"
        sheet.parent.mkdir(parents=True, exist_ok=True)
        media.contact_sheet(v, sheet, results[-1]["duration"])
        print(sheet)
    save(ROOT / "styles" / f"{a.name}.json", build_style(a.name, results))


def plan(a):
    style = json.loads((ROOT / "styles" / f"{a.style}.json").read_text())
    clips = []
    for v in media.list_videos(a.clips):
        r = analyze(v, a.whisper_model, speech=style["mode"] == "talking" and not a.music)
        clips.append({"path": str(v.resolve()), "duration": r["duration"], "colour": r["colour"],
                      "moments": r["moments"], "filmed": r["filmed"],
                      "words": r["transcript"]["words"]})
    undated = [c["path"] for c in clips if c["filmed"] is None]
    if undated:
        print("WARNING: no filming time, placed last by name:", *undated, sep="\n  ")
    clips.sort(key=lambda c: (c["filmed"] is None, c["filmed"] or 0, c["path"]))
    if a.size:
        style["width"], style["height"] = {"9:16": (1080, 1920), "4:5": (1080, 1350)}[a.size]
    beats, start = [], a.music_start or 0.0
    if a.music:
        with tempfile.TemporaryDirectory() as tmp:
            wav = media.extract_audio(a.music, Path(tmp) / "m.wav")
            beats = find_beats(wav)[1]
            if a.music_start is None:
                # Like the references: a moment of build-up, then the drop. Begin exactly on a beat.
                lead = max(0.0, find_drop(wav) - 1.5)
                start = min(beats, key=lambda b: abs(b - lead)) if beats and lead else 0.0
            beats = [b - start for b in beats if b >= start - 0.01]
    result = make_plan(clips, style, str(Path(a.music).resolve()) if a.music else None, beats, a.duration, start)
    path = ROOT / "output" / f"{a.name}.plan.json"
    save(path, result)
    return path


def main(argv=None):
    p = argparse.ArgumentParser(prog="reelkit", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download reference reels")
    f.add_argument("urls", nargs="+")
    f.add_argument("--cookies")
    s = sub.add_parser("learn", help="turn reference videos into a style")
    s.add_argument("name")
    s.add_argument("videos", nargs="*", help="files or folders, default references/")
    r = sub.add_parser("render", help="render an edit list")
    r.add_argument("plan")
    r.add_argument("output")
    for cmd, text in (("plan", "write an edit list only"), ("edit", "plan and render")):
        e = sub.add_parser(cmd, help=text)
        e.add_argument("style")
        e.add_argument("clips", nargs="?", default=ROOT / "inbox")
        e.add_argument("--music")
        e.add_argument("--music-start", type=float, help="seconds into the song; default finds the drop")
        e.add_argument("--duration", type=float, help="default: long enough to use every clip once")
        e.add_argument("--size", choices=["9:16", "4:5"])
        e.add_argument("--name", default="edit")
        e.add_argument("--whisper-model", default="small")
    s.add_argument("--whisper-model", default="small")
    a = p.parse_args(argv)
    if a.cmd == "fetch":
        media.fetch(a.urls, ROOT / "references", a.cookies)
    elif a.cmd == "learn":
        learn(a)
    elif a.cmd == "render":
        print(render(json.loads(Path(a.plan).read_text()), a.output))
    else:
        path = plan(a)
        if a.cmd == "edit":
            print(render(json.loads(path.read_text()), ROOT / "output" / f"{a.name}.mp4"))


if __name__ == "__main__":
    main()
