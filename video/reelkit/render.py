"""Render an edit list with FFmpeg: reframe, zoom, colour match, captions, music."""
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from .media import probe, run, sdr_filter


def write_lut(path, source, target, strength, size=17):
    """.cube file that moves the source clip's Lab statistics towards the reference's."""
    scale, shift = np.array([100 / 255, 1, 1]), np.array([0, 128, 128])
    ms, mt = ((np.array(c["mean"]) - shift) * scale for c in (source, target))
    ss, st = (np.array(c["std"]) * scale for c in (source, target))
    axis = np.linspace(0, 1, size, dtype=np.float32)
    b, g, r = np.meshgrid(axis, axis, axis, indexing="ij")  # .cube order: red changes fastest
    rgb = np.stack([r, g, b], -1).reshape(-1, 1, 3)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    # Keep day looking like day and night like night: borrow only a little of the reference's brightness.
    mt = np.array([ms[0] + np.clip(mt[0] - ms[0], -8, 8), mt[1], mt[2]])
    moved = (lab - ms) * np.clip(st / np.maximum(ss, 1e-3), 0.7, 1.4) + mt
    out = cv2.cvtColor((lab + (moved - lab) * strength).astype(np.float32), cv2.COLOR_LAB2RGB)
    rows = "\n".join("%.5f %.5f %.5f" % tuple(x) for x in np.clip(out, 0, 1).reshape(-1, 3))
    Path(path).write_text(f"LUT_3D_SIZE {size}\n{rows}\n")


def ass_time(t):
    cs = round(max(t, 0) * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_captions(path, words, cap, width, height):
    groups, current = [], []
    for w in words:
        if current and (len(current) >= cap["words"] or w["start"] - current[-1]["end"] > 0.6):
            groups.append(current)
            current = []
        current.append(w)
    if current:
        groups.append(current)
    rgb = cap["colour"]
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, BorderStyle, Outline, Alignment",
             f"Style: Main,{cap['font']},{round(cap['size'] * height)},&H00{rgb[4:]}{rgb[2:4]}{rgb[:2]},&H00000000,"
             f"-1,1,{cap['outline']},5", "", "[Events]",
             "Format: Layer, Start, End, Style, Text"]
    for i, g in enumerate(groups):
        end = g[-1]["end"] + 0.15
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0]["start"])
        text = " ".join(w["text"] for w in g).replace("\\", "").replace("{", "(").replace("}", ")")
        text = text.upper() if cap["uppercase"] else text
        lines.append(f"Dialogue: 0,{ass_time(g[0]['start'])},{ass_time(end)},Main,"
                     f"{{\\pos({width // 2},{round(cap['y'] * height)})}}{text}")
    Path(path).write_text("\n".join(lines) + "\n")


DV_RATE = "30000/1001"

# Measured against real camcorder reels: soft and clean with no grain, exposed low with dark interiors,
# muted slightly cool colour, smeared chroma, and a faint sharpening edge added by the camera.
HANDICAM = [
    "format=gbrp,split[pic][lit];[lit]curves=all='0/0 0.9/0 1/1',gblur=sigma=7:sigmaV=5[glow];"
    "[pic][glow]blend=all_mode=screen:all_opacity=0.15",
    "curves=all='0/0 0.15/0.05 0.4/0.21 0.6/0.37 0.8/0.59 0.92/0.79 1/0.94'",
    "curves=r='0/0 0.5/0.485 1/0.985':g='0/0.004 0.5/0.503 1/1':b='0/0.01 0.5/0.52 1/1'",
    "eq=saturation=0.68", "format=yuv444p", "gblur=sigma=1.1:sigmaV=0.65:planes=1",
    "gblur=sigma=2.2:sigmaV=0.8:planes=6", "unsharp=7:3:0.55:3:3:0",
]


def segment_filter(seg, plan, lut, hdr=False):
    w, h, fps = plan["width"], plan["height"], plan["fps"]
    seconds, z = seg["frames"] / fps, seg["zoom_per_s"]
    handicam = plan.get("look") == "handicam"
    chain = [f"fps={fps}", f"scale={w}:{h}:force_original_aspect_ratio=increase",
             f"crop={w}:{h}:(iw-ow)*{seg.get('x', 0.5)}:(ih-oh)*{seg.get('y', 0.5)}"]
    if handicam:
        chain.append("scale=720:480:flags=area")  # DV frame; stretched back to shape after the tape step
        w, h = 720, 480
    if hdr:
        chain.append(sdr_filter(True).rstrip(","))
    if seg.get("gamma", 1) != 1:
        chain.append(f"eq=gamma={seg['gamma']}")
    if abs(z) >= 0.005:
        # A pull-out starts enlarged and settles at 1, so the frame is always covered.
        expr = f"1+{z:.5f}*t" if z > 0 else f"1+{-z:.5f}*max({seconds:.4f}-t\\,0)"
        chain += [f"scale=w='2*ceil({w}*({expr})/2)':h='2*ceil({h}*({expr})/2)':eval=frame", f"crop={w}:{h}"]
    if lut:
        chain.append(f"lut3d=file={lut}")
    if handicam:
        chain += HANDICAM
    return ",".join([*chain, "setsar=1", "format=yuv420p" if not handicam else "format=yuv411p"])


def render(plan, output):
    if not plan["segments"]:
        raise ValueError("the edit list has no segments")
    output, fps = Path(output).resolve(), plan["fps"]
    output.parent.mkdir(parents=True, exist_ok=True)
    total = sum(s["frames"] for s in plan["segments"]) / fps
    info = {src: probe(src) for src in {s["src"] for s in plan["segments"]}}
    has_audio = {src: i["has_audio"] for src, i in info.items()}
    with tempfile.TemporaryDirectory(prefix="reelkit") as tmp:
        tmp = Path(tmp)

        handicam = plan.get("look") == "handicam"
        # Handicam shots really go through the MiniDV tape format. It only runs at 29.97 frames per second, so frames
        # are relabelled going in and back to the edit's rate on joining; none are added or dropped.
        codec = ["-c:v", "dvvideo", "-r", DV_RATE] if handicam else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16"]
        retime = f",setpts=N/({DV_RATE}*TB)" if handicam else ""

        def one(job):
            i, s = job
            lut, dst = None, tmp / f"{i:04d}.mkv"
            # Whole samples counted from the start of the edit, so audio and picture cannot drift apart.
            samples = round((s["at"] + s["frames"]) * 48000 / fps) - round(s["at"] * 48000 / fps)
            if plan["colour"] and s["colour"] and plan["colour_strength"] > 0:
                lut = tmp / f"{i:04d}.cube"
                write_lut(lut, s["colour"], plan["colour"], plan["colour_strength"])
            cmd = ["ffmpeg", "-v", "error", "-y", "-ss", s["start"], "-i", s["src"]]
            if not has_audio[s["src"]]:
                cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            run([*cmd, "-map", "0:v:0",
                 "-vf", segment_filter(s, plan, lut, info[s["src"]]["hdr"]) + ",tpad=stop_mode=clone:stop_duration=1" + retime,
                 "-frames:v", s["frames"], *codec,
                 dst, "-map", "0:a:0" if has_audio[s["src"]] else "1:a:0",
                 "-af", f"aresample=48000,apad,atrim=end_sample={samples}", "-c:a", "pcm_s16le", "-ac", "2",
                 dst.with_suffix(".wav")])
            return dst

        with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
            parts = list(pool.map(one, enumerate(plan["segments"])))
        # Picture and sound are joined separately: joined together, each small length mismatch delays the next cut.
        for name, files in (("v.txt", parts), ("a.txt", [p.with_suffix(".wav") for p in parts])):
            (tmp / name).write_text("".join(f"file '{f}'\n" for f in files))
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", tmp / "v.txt"]
        if plan["music"]:
            cmd += ["-ss", plan.get("music_start", 0), "-i", plan["music"]]
        else:
            cmd += ["-f", "concat", "-safe", "0", "-i", tmp / "a.txt"]
        video = [f"setpts=N/({fps}*TB)"]
        if handicam:
            video.append(f"scale={plan['width']}:{plan['height']}:flags=bicubic,setsar=1")
        if plan["words"] and plan["captions"]["enabled"]:
            write_captions(tmp / "c.ass", plan["words"], plan["captions"], plan["width"], plan["height"])
            video.append(f"ass={tmp / 'c.ass'}")
        audio = f"apad,atrim=0:{total:.6f},loudnorm=I=-14:TP=-1.5:LRA=11"
        if plan["music"]:
            audio += f",afade=t=out:st={max(0, total - 0.6):.3f}:d=0.6"
        run([*cmd, "-map", "0:v", "-map", "1:a:0", "-vf", ",".join(video), "-af", audio, "-t", f"{total:.6f}",
             "-r", fps, "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "16M", "-bufsize", "32M", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", output])
    return output
