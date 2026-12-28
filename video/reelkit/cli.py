"""reelkit fetch | learn | plan | render | edit"""
import argparse
import json
import tempfile
from pathlib import Path

from . import media
from .analyze import analyze, find_beats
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
    videos = media.list_videos(a.videos)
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
        r = analyze(v, a.whisper_model, speech=not a.music)
        clips.append({"path": str(v.resolve()), "duration": r["duration"], "colour": r["colour"],
                      "words": r["transcript"]["words"]})
    beats = []
    if a.music:
        with tempfile.TemporaryDirectory() as tmp:
            beats = find_beats(media.extract_audio(a.music, Path(tmp) / "m.wav"))[1]
    result = make_plan(clips, style, str(Path(a.music).resolve()) if a.music else None, beats, a.duration)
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
    s.add_argument("videos", nargs="?", default=ROOT / "references")
    r = sub.add_parser("render", help="render an edit list")
    r.add_argument("plan")
    r.add_argument("output")
    for cmd, text in (("plan", "write an edit list only"), ("edit", "plan and render")):
        e = sub.add_parser(cmd, help=text)
        e.add_argument("style")
        e.add_argument("clips", nargs="?", default=ROOT / "inbox")
        e.add_argument("--music")
        e.add_argument("--duration", type=float)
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
