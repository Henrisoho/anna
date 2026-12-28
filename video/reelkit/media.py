"""Thin wrappers around ffmpeg/ffprobe and yt-dlp."""
import json
import subprocess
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
    return {
        "duration": float(info["format"]["duration"]),
        "width": video["width"],
        "height": video["height"],
        "fps": num / den if den else 30.0,
        "has_audio": any(s["codec_type"] == "audio" for s in info["streams"]),
    }


def extract_audio(src, dst, rate=22050):
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", rate, dst])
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
    cmd = ["yt-dlp", "--no-playlist", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "--write-info-json",
           "--sleep-interval", "2", "--max-sleep-interval", "5", "-o", str(Path(dest) / "%(id)s.%(ext)s")]
    if cookies:
        cmd += ["--cookies", cookies]
    subprocess.run([*cmd, "--", *urls], check=True)
