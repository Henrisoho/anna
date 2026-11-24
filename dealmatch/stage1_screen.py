"""Stage 1, pass 1: cheap screen of everyone on free endpoints (Apple Podcasts search, YouTube search).
Finds podcast episodes and videos that name the person, scores each against the identity card,
writes data/sources/{person_id}.jsonl and data/media_footprint.csv.
Usage: python3 -m dealmatch.stage1_screen fetch [limit|all] [ids_file]   (slow, resumable, run in background)
       python3 -m dealmatch.stage1_screen score                           (writes outputs from whatever is cached)
Raw responses are cached per person and source in config paths.raw_cache.
"""
import csv, json, math, os, re, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import requests
from dealmatch.common import CFG, people, path, norm, log, skip_reason

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}
S = CFG["screen"]
try:
    WD = json.load(open("/home/user/datasets/enrich/wd_props.json"))
except OSError:
    WD = {}
SOCIAL = {"x": "https://x.com/{}", "linkedin": "https://www.linkedin.com/in/{}/", "insta": "https://www.instagram.com/{}/",
          "fb": "https://www.facebook.com/{}", "website": "{}"}


def get(url, tries=4):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=25)
            if r.status_code == 200:
                return r.text
            if r.status_code in (403, 429, 503):
                time.sleep(15 * (i + 1)); continue
            return ""
        except requests.RequestException:
            time.sleep(5 * (i + 1))
    return ""


def itunes(name):
    q = urllib.parse.quote(f'"{name}"')
    t = get(f"https://itunes.apple.com/search?term={q}&media=podcast&entity=podcastEpisode&limit={S['itunes_limit']}")
    try:
        return json.loads(t).get("results", []) if t else []
    except json.JSONDecodeError:
        return []


def youtube(query):
    h = get("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", h or "")
    if not m:
        return []
    out = []
    def walk(o):
        if isinstance(o, dict):
            if "videoRenderer" in o:
                v = o["videoRenderer"]
                txt = lambda k: " ".join(x.get("text", "") for x in (v.get(k) or {}).get("runs", [])) or (v.get(k) or {}).get("simpleText", "")
                snip = " ".join(x.get("text", "") for s in v.get("detailedMetadataSnippets", []) for x in s["snippetText"].get("runs", []))
                out.append({"id": v.get("videoId"), "title": txt("title"), "channel": txt("ownerText"),
                            "length": (v.get("lengthText") or {}).get("simpleText", ""),
                            "views": (v.get("viewCountText") or {}).get("simpleText", ""),
                            "published": (v.get("publishedTimeText") or {}).get("simpleText", ""), "snippet": snip})
                return
            for x in o.values(): walk(x)
        elif isinstance(o, list):
            for x in o: walk(x)
    try:
        walk(json.loads(m.group(1)))
    except json.JSONDecodeError:
        pass
    return out


def cached(pid, src):
    p = os.path.join(path("raw_cache"), f"{pid}.{src}.json")
    return json.load(open(p)) if os.path.exists(p) else None


def store(pid, src, data):
    p = os.path.join(path("raw_cache"), f"{pid}.{src}.json")
    json.dump(data, open(p + ".tmp", "w")); os.replace(p + ".tmp", p)


def fetch_itunes_loop(rows):
    """Apple allows roughly 20 searches a minute per IP: one thread, paced at 4s, short pause on 403."""
    for r in rows:
        if cached(r["person_id"], "itunes") is not None:
            continue
        t0 = time.time()
        res = itunes(r["name"])
        store(r["person_id"], "itunes", res)
        time.sleep(max(0, 4.0 - (time.time() - t0)))


def fetch_yt(r):
    if cached(r["person_id"], "yt") is None:
        store(r["person_id"], "yt", youtube(f'"{r["name"]}"') + youtube(f'"{r["name"]}" interview'))


def secs(length):
    p = [int(x) for x in length.split(":") if x.isdigit()] if length else []
    return sum(v * 60 ** i for i, v in enumerate(reversed(p)))


def contains(hay, needle):
    return f" {' '.join(needle)} " in f" {' '.join(hay)} "


def judge(card, text):
    """identity confidence for one item: high = name + an org term, medium = name only, None = name absent"""
    t = norm(text)
    if not any(contains(t, norm(v)) for v in card["variants"] if norm(v)):
        return None
    return "high" if set(card["org_terms"]) & set(t) else "medium"


def appearance(card, title, desc="", outlet=""):
    """'appearance' when the wording says they are on the show (guest, interview, talk), 'own_channel' for their
    own channel or feed, else 'mention' (news or commentary about them). Agents verify later."""
    if any(norm(v) and norm(v) == norm(outlet) for v in card["variants"]):
        return "own_channel"
    for v in card["variants"]:
        n = r"\s+".join(re.escape(x) for x in v.split())
        t = title or ""
        if (re.search(rf"\b(with|w/|ft\.?|feat\.?|featuring|guest:?|interview(?:s|ing)?|conversation with|fireside chat with|"
                      rf"talks? with|sits? down with|joined by|hosted by|keynote(?: by| from)?|meet)\s*:?\s+{n}\b", t, re.I)
                or re.search(rf"^\s*(?:#?\d+\s*[:.|-]\s*)?{n}\s*(?::|\bon\b|\btalks\b|\bexplains\b|\bshares\b|"
                             rf"\breflects\b|\bdiscusses\b|\bsays\b|\binterview\b|[|\-–—(])", t, re.I)
                or re.search(rf"[|\-–—:]\s*{n}\s*(?:\(.*\))?\s*$", t, re.I)
                or re.search(rf"{n}\s*(?:,|\()\s*(?:co-?founder|founder|ceo|chair|president|owner|executive chair)", t, re.I)
                or re.search(rf"\b(our guest(?: is| today is)?|joined by|welcome|we talk with|we speak with|sat down with|"
                             rf"conversation with|interview with)\s+(?:\w+\s+){{0,6}}?{n}\b|{n}\s+joins\b", desc or "", re.I)):
            return "appearance"
    return "mention"


FAMILY = re.compile(r"recital|birthday|wedding|baby|first steps|graduation|lacrosse|wall ball|little league|"
                    r"christening|bar mitzvah|bat mitzvah|grandkids|family (album|vacation)|kids in pool", re.I)
PUBLIC_EVENT = re.compile(r"speech|keynote|commencement|address|interview|official|cover|band|lessons|tribute", re.I)


def private_family(v):
    """Home videos of family events or children (do-not-use): small personal uploads with family-event titles."""
    try: views = int(re.sub(r"[^\d]", "", v.get("views", "")) or 0)
    except ValueError: views = 0
    return views < 5000 and bool(FAMILY.search(v["title"])) and not PUBLIC_EVENT.search(v["title"])


def screen(r):
    pid = r["person_id"]
    card = json.load(open(os.path.join(path("identity_dir"), pid + ".json")))
    raw = {"itunes": cached(pid, "itunes") or [], "yt": cached(pid, "yt") or []}
    items, seen = [], set()
    for e in raw["itunes"]:
        url = e.get("trackViewUrl") or e.get("episodeUrl")
        if not url or url in seen:
            continue
        conf = judge(card, " ".join([e.get("trackName", ""), e.get("description", "") or e.get("shortDescription", "")]))
        if conf:
            seen.add(url)
            items.append({"person_id": pid, "type": "podcast_episode", "url": url, "audio_url": e.get("episodeUrl", ""),
                          "feed_url": e.get("feedUrl", ""), "title": e.get("trackName", ""), "outlet": e.get("collectionName", ""),
                          "date": (e.get("releaseDate") or "")[:10], "length_sec": int((e.get("trackTimeMillis") or 0) / 1000),
                          "language": "", "name_in_title": bool(judge(card, e.get("trackName", ""))),
                          "role": appearance(card, e.get("trackName", ""), e.get("description", ""), e.get("collectionName", "")),
                          "identity_confidence": conf, "found_by": "itunes_search"})
    for v in raw["yt"]:
        url = f"https://www.youtube.com/watch?v={v['id']}"
        if url in seen:
            continue
        conf = judge(card, " ".join([v["title"], v["channel"], v["snippet"]]))
        if conf and private_family(v):
            continue
        if conf:
            seen.add(url)
            s = secs(v["length"])
            items.append({"person_id": pid, "type": "video" if s >= S["min_video_seconds"] else "clip", "url": url,
                          "title": v["title"], "outlet": v["channel"], "date": v["published"], "length_sec": s,
                          "views": v["views"], "language": "", "name_in_title": bool(judge(card, v["title"])),
                          "role": appearance(card, v["title"], v["snippet"], v["channel"]),
                          "identity_confidence": conf, "found_by": "youtube_search"})
    qid = (card.get("wikidata_url") or "").rsplit("/", 1)[-1]
    for kind, fmt in SOCIAL.items():
        for v in WD.get(qid, {}).get(kind, [])[:2]:
            items.append({"person_id": pid, "type": "social_account" if kind != "website" else "own_site",
                          "url": fmt.format(v), "title": f"{kind} (Wikidata)", "outlet": kind, "date": "", "length_sec": 0,
                          "language": "", "name_in_title": True, "role": "own_writing", "identity_confidence": "high",
                          "found_by": "wikidata"})
    # pass 2 (agents): extra sources and corrections to the screen items
    ap = os.path.join(path("sources_dir"), pid + ".agent.jsonl")
    agent, agent_done, fixes = [], False, {}
    if os.path.exists(ap):
        for line in open(ap):
            try: d = json.loads(line)
            except json.JSONDecodeError: continue
            if d.get("done"): agent_done = True
            elif "verify" in d: fixes[d["verify"]] = d
            elif d.get("identity_confidence") in ("high", "medium"): agent.append(d)
    # apply agent corrections to screen items: drop wrong-person hits, update role and confidence
    kept = []
    for it in items:
        fx = fixes.get(it["url"])
        if fx:
            if fx.get("identity_confidence") in ("wrong_person", "low") or fx.get("exclude"):
                continue
            it = {**it, "role": fx.get("role", it["role"]), "identity_confidence": fx.get("identity_confidence", it["identity_confidence"]), "verified_by_agent": True}
        kept.append(it)
    items = kept
    with open(os.path.join(path("sources_dir"), pid + ".jsonl"), "w") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    def c(types=("podcast_episode", "video"), conf=None, role=None):
        return sum(1 for i in items if i["type"] in types and (conf is None or i["identity_confidence"] == conf)
                   and (role is None or (i["role"] in ("appearance", "own_channel")) == (role == "appearance")))
    app_hi, app_med = c(conf="high", role="appearance"), c(conf="medium", role="appearance")
    men_hi, men_med = c(conf="high", role="mention"), c(conf="medium", role="mention")
    ambiguous = (app_med + men_med) > 3 * max(1, app_hi + men_hi)    # name hits mostly lack any company term
    score = 3 * sum(1 for d in agent if d.get("role") in ("appearance", "own_writing")) + 4 * app_hi + (1 if ambiguous else 2) * app_med + 1 * men_hi + 0.3 * men_med + 0.3 * c(("clip",)) + (8 if card["wikipedia_url"] and card.get("wikipedia_check") == "ok" else 0)
    footprint = round(min(100, 25 * math.log10(1 + score)), 1)
    log(pid, "stage1_screen", items=len(items), footprint=footprint)
    return {"person_id": pid, "name": card["name"], "media_footprint": footprint,
            "podcast_appearances": c(("podcast_episode",), role="appearance"), "video_appearances": c(("video",), role="appearance"),
            "appearances_high_conf": app_hi, "podcast_mentions": c(("podcast_episode",), role="mention"),
            "video_mentions": c(("video",), role="mention"), "clips": c(("clip",)),
            "has_wikipedia": bool(card["wikipedia_url"]),
            "agent_sources": len(agent), "agent_appearances": sum(1 for d in agent if d.get("role") in ("appearance", "own_writing")),
            "agent_topic_hints": sum(1 for d in agent if d.get("topics_hint")), "agent_done": agent_done,
            "name_ambiguous": ambiguous, "skip": skip_reason(r),
            "podcast_search_done": cached(pid, "itunes") is not None}


def nw(r):
    try: return float(r["latest_net_worth_usd_m"])
    except ValueError: return 0.0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "score"
    rows = people()
    if len(sys.argv) > 3:
        ids = set(open(sys.argv[3]).read().split()); rows = [r for r in rows if r["person_id"] in ids]
    if os.environ.get("SCREEN_ORDER") == "asc_under_1b":
        # lowest known net worth first, under $1B; then unknown; billionaires last
        rows.sort(key=lambda r: (0 if 0 < nw(r) < 1000 else 1 if nw(r) == 0 else 2, nw(r)))
    else:
        rows.sort(key=lambda r: (not r["wikipedia_url"], -nw(r)))
    if len(sys.argv) > 2 and sys.argv[2] != "all":
        rows = rows[: int(sys.argv[2])]
    os.makedirs(path("raw_cache"), exist_ok=True)
    if mode == "fetch":                      # long-running: YouTube pool and the paced Apple lane in parallel
        import threading
        t = threading.Thread(target=fetch_itunes_loop, args=(rows,)); t.start()
        with ThreadPoolExecutor(S["workers"]) as ex:
            for i, _ in enumerate(ex.map(fetch_yt, rows), 1):
                if i % 200 == 0:
                    print(time.strftime("%H:%M"), i, "youtube done", flush=True)
        print("youtube finished", flush=True); t.join(); print("podcast search finished", flush=True)
        sys.exit()
    rows = [r for r in rows if cached(r["person_id"], "yt") is not None or cached(r["person_id"], "itunes") is not None]
    out = [screen(r) for r in rows]
    fp = os.path.join(os.path.dirname(path("outreach")), "media_footprint.csv")
    out.sort(key=lambda r: -r["media_footprint"])
    with open(fp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    print(f"{len(out)} scored -> {fp}")
