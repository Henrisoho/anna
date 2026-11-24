"""Readable summary of source manifests for people with agent results.
Usage: python3 research/discovery/report.py > research/discovery/REPORT.md
"""
import collections, csv, glob, json, os, re

fp = {r["person_id"]: r for r in csv.DictReader(open("data/media_footprint.csv"))}
pids = sorted({os.path.basename(f).split(".")[0] for f in glob.glob("data/sources/*.agent.jsonl")},
              key=lambda p: -float(fp.get(p, {}).get("media_footprint", 0) or 0))
print("# Source discovery report\n")
print("Per person: sources found by the free screen plus the agents, by type, and the personal topics visible so far.")
print("Counts exclude low-confidence and wrong-person items. Topic hints come from titles and snippets, not yet from transcripts.\n")
print("| Person | Footprint | Total | Podcasts | Video/talks | Written | Own writing | Philanthropy/ownership | Second-degree | Non-English | Books, films, shows | Topic hints |")
print("|---|---|---|---|---|---|---|---|---|---|---|---|")
tot = collections.Counter()
for p in pids:
    items, seen, culture = [], set(), []
    for f in (f"data/sources/{p}.jsonl", f"data/sources/{p}.agent.jsonl"):
        if not os.path.exists(f): continue
        for l in open(f):
            try: d = json.loads(l)
            except json.JSONDecodeError: continue
            if d.get("culture_ref"):
                c = d["culture_ref"]
                if c.get("identity_confidence", "high") in ("high", "medium") and c.get("work"):
                    culture.append(f"{c['work']} ({c.get('how', '')})")
                continue
            if "url" not in d or d["url"] in seen or d.get("identity_confidence") not in ("high", "medium"): continue
            seen.add(d["url"]); items.append(d)
    t = collections.Counter(d.get("type", "") for d in items)
    pod = t["podcast_episode"]
    vid = t["video"] + t["talk"] + t["clip"]
    wr = t["article_interview"] + t["profile"]
    own = t["op_ed"] + t["book"] + t["newsletter"] + t["own_site"] + t["social_account"]
    phil = t["philanthropy"] + t["ownership"] + t["filing"]
    sec = t["second_degree"] + sum(1 for d in items if d.get("role") == "second_degree" and d.get("type") != "second_degree")
    ne = sum(1 for d in items if d.get("language") and d["language"] not in ("en", ""))
    hints = collections.Counter()
    for d in items:
        for h in re.split(r"[,;/]", d.get("topics_hint", "") or ""):
            h = h.strip().lower()
            if h and h not in ("business", "career", "leadership", "ai", "technology", "investing", "biography", "entrepreneurship", "philanthropy"):
                hints[h] += 1
    top = ", ".join(f"{h} ({n})" for h, n in hints.most_common(6))
    name = fp.get(p, {}).get("name", p)
    cul = "; ".join(dict.fromkeys(culture))[:220].replace("|", "/")
    print(f"| {name} | {fp.get(p, {}).get('media_footprint', '')} | {len(items)} | {pod} | {vid} | {wr} | {own} | {phil} | {sec} | {ne} | {cul} | {top} |")
    tot["people"] += 1; tot["sources"] += len(items)
print(f"\n{tot['people']} people, {tot['sources']} sources.")
