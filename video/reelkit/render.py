"""Render an edit list with FFmpeg: reframe, zoom, colour match, captions, music."""
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from .camcorder import Camcorder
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


def camcorder_shot(seg, plan, hdr, dst):
    """Develop one shot through the camcorder model, then record it the way the camera does: 17 Mbps interlaced
    H.264 carrying progressive frames (its PF30 mode)."""
    w, h, fps = plan["width"], plan["height"], plan["fps"]
    chain = [f"fps={fps}", f"scale={w}:{h}:force_original_aspect_ratio=increase" + (":in_color_matrix=bt2020" if hdr else ""),
             f"crop={w}:{h}:(iw-ow)*{seg.get('x', 0.5)}:(ih-oh)*{seg.get('y', 0.5)}",
             "tpad=stop_mode=clone:stop_duration=1", "format=rgb48le"]
    read = subprocess.Popen([str(c) for c in ["ffmpeg", "-v", "error", "-ss", seg["start"], "-i", seg["src"], "-map", "0:v:0", "-vf",
                             ",".join(chain), "-frames:v", seg["frames"], "-f", "rawvideo", "-"]], stdout=subprocess.PIPE)
    write = subprocess.Popen([str(c) for c in ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                              "-r", fps, "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,setfield=tff,format=yuv420p",
                              "-c:v", "libx264", "-preset", "veryfast", "-flags", "+ildct+ilme", "-g", "15", "-bf", "2",
                              "-b:v", "16M", "-maxrate", "17M", "-bufsize", "17M", "-colorspace", "bt709",
                              "-color_primaries", "bt709", "-color_trc", "bt709", dst]], stdin=subprocess.PIPE)
    camera = Camcorder(ev=seg.get("ev", 0.0))
    size = w * h * 6
    for _ in range(seg["frames"]):
        raw = read.stdout.read(size)
        if len(raw) < size:
            break
        write.stdin.write(camera(np.frombuffer(raw, np.uint16).reshape(h, w, 3), hdr).tobytes())
    write.stdin.close()
    if read.wait() or write.wait():
        raise RuntimeError(f"could not develop {seg['src']} at {seg['start']}")


def segment_filter(seg, plan, lut, hdr=False):
    w, h, fps = plan["width"], plan["height"], plan["fps"]
    seconds, z = seg["frames"] / fps, seg["zoom_per_s"]
    chain = [f"fps={fps}", f"scale={w}:{h}:force_original_aspect_ratio=increase",
             f"crop={w}:{h}:(iw-ow)*{seg.get('x', 0.5)}:(ih-oh)*{seg.get('y', 0.5)}"]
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
    return ",".join([*chain, "setsar=1", "format=yuv420p"])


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
            if handicam:
                camcorder_shot(s, plan, info[s["src"]]["hdr"], dst)
                picture = []
            else:
                picture = ["-map", "0:v:0", "-vf", segment_filter(s, plan, lut, info[s["src"]]["hdr"])
                           + ",tpad=stop_mode=clone:stop_duration=1", "-frames:v", s["frames"], "-c:v", "libx264",
                           "-preset", "veryfast", "-crf", "16", dst]
            run([*cmd, *picture, "-map", "0:a:0" if has_audio[s["src"]] else "1:a:0",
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
            video.append("setfield=prog")  # the interlaced flag was only for the camera's recording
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
