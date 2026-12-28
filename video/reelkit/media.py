"""Thin wrappers around ffmpeg/ffprobe and yt-dlp."""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}


def run(cmd):
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f"{cmd[0]} failed: {p.stderr.strip()[-1500:]}")
    return p.stdout


def probe(path):
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise ValueError(f"{path} has no video stream")
    num, den = (int(x) for x in video["avg_frame_rate"].split("/"))
    width, height = video["width"], video["height"]
    if any(abs(int(d.get("rotation", 0))) in (90, 270) for d in video.get("side_data_list", [])):
        width, height = height, width  # phones store portrait video sideways; ffmpeg turns it upright
    return {
        "duration": float(info["format"]["duration"]),
        "width": width,
        "height": height,
        "hdr": video.get("color_transfer") in ("arib-std-b67", "smpte2084"),
        "filmed": filmed_at(path, info["format"].get("tags", {})),
        "fps": num / den if den else 30.0,
        "has_audio": any(s["codec_type"] == "audio" for s in info["streams"]),
    }


def filmed_at(path, tags):
    """When the clip was shot, as a Unix time: camera metadata first, then a date in the file name, else None.

    File modification time is not used, because copying or uploading resets it.
    """
    for key in ("com.apple.quicktime.creationdate", "creation_time"):
        if tags.get(key):
            try:
                t = datetime.fromisoformat(tags[key])
            except ValueError:
                continue
            if t.year > 1990:  # cameras without a clock write 1904 or 1970
                return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    m = re.search(r"(20\d\d)[-_]?(\d\d)[-_]?(\d\d)[-_ T]?(?:at )?(\d\d)[-_.:]?(\d\d)[-_.:]?(\d\d)", Path(path).stem)
    try:
        return datetime(*map(int, m.groups()), tzinfo=timezone.utc).timestamp() if m else None
    except ValueError:
        return None


def sdr_filter(hdr):
    """Convert iPhone style HDR to normal colour; without this it renders grey and washed out."""
    return ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,") if hdr else ""


def extract_audio(src, dst, rate=22050):
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", rate, dst])
    return dst


def make_proxy(src, dst, hdr=False):
    """Small copy with frequent keyframes: far faster to scan and seek than a 1440p60 original."""
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-an", "-vf", "scale=360:-2," + sdr_filter(hdr) + "setsar=1", "-c:v", "libx264",
         "-preset", "ultrafast", "-crf", "18", "-g", "10", "-pix_fmt", "yuv420p", dst])
    return dst


def contact_sheet(src, dst, duration, cols=5, rows=4):
    """Evenly spaced frames in one image, so an agent can look at captions, framing and grade."""
    n = cols * rows
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf",
         f"fps={n / max(duration, 0.1):.6f},scale=270:-2,tile={cols}x{rows}:padding=4", "-frames:v", "1", dst])


def list_videos(path):
    path = Path(path)
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise FileNotFoundError(path)
    return sorted(p for p in path.iterdir() if p.suffix.lower() in VIDEO_EXT)


def fetch(urls, dest, cookies=None):
    """Download reels. Public ones usually need no login; pass a cookies.txt only if Instagram asks for one."""
    cmd = [sys.executable, "-m", "yt_dlp", "--no-playlist", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "--write-info-json",
           "--sleep-interval", "2", "--max-sleep-interval", "5", "-o", str(Path(dest) / "%(id)s.%(ext)s")]
    if cookies:
        cmd += ["--cookies", cookies]
    subprocess.run([*cmd, "--", *urls], check=True)
