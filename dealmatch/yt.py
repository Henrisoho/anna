"""YouTube search helper for discovery agents. Prints one JSON line per video.
Usage: python3 -m dealmatch.yt "<query>" [more queries...]
"""
import json, sys
from dealmatch.stage1_screen import youtube, secs

for q in sys.argv[1:]:
    for v in youtube(q):
        print(json.dumps({"query": q, "url": f"https://www.youtube.com/watch?v={v['id']}", "title": v["title"],
                          "channel": v["channel"], "length_sec": secs(v["length"]), "published": v["published"],
                          "views": v["views"], "snippet": v["snippet"][:200]}, ensure_ascii=False))
