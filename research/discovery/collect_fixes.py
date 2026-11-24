"""Collect identity_fix lines written by discovery agents.
- wikipedia_wrong: applied automatically to research/discovery/identity_overrides.json (link, Wikidata, and any age
  that came from Wikidata are cleared). Removing a wrong link is always the safe direction.
- deceased, card_wrong, wikipedia_right: listed in research/discovery/IDENTITY_FIXES.md for a human check.
Usage: python3 research/discovery/collect_fixes.py
"""
import csv, glob, json, os

ov_p = "research/discovery/identity_overrides.json"
ov = json.load(open(ov_p)) if os.path.exists(ov_p) else {}
rows = {r["person_id"]: r for r in csv.DictReader(open("data/uhnw_outreach.csv"))}
review, auto = [], 0
for f in sorted(glob.glob("data/sources/*.agent.jsonl")):
    pid = os.path.basename(f).split(".")[0]
    for line in open(f):
        try: d = json.loads(line)
        except json.JSONDecodeError: continue
        fx = d.get("identity_fix")
        if not fx: continue
        r = rows.get(pid, {})
        if fx == "wikipedia_wrong":
            o = ov.setdefault(pid, {})
            if o.get("wikipedia_url") != "":
                o.update({"wikipedia_url": "", "wikidata_url": ""})
                if r.get("age_source") == "Wikidata":
                    o["age"] = ""
                o.setdefault("note", f"Wikipedia link was a different person ({d.get('wrong_url', '')}): {d.get('reason', '')}")
                auto += 1
        else:
            review.append((pid, r.get("name", ""), fx, {k: v for k, v in d.items() if k != "identity_fix"}))
json.dump(ov, open(ov_p, "w"), indent=1, ensure_ascii=False)
with open("research/discovery/IDENTITY_FIXES.md", "w") as out:
    out.write("# Identity fixes reported by discovery agents (to check)\n\n")
    out.write("Wrong Wikipedia links are removed automatically. Everything below needs a human check before it is applied.\n\n")
    out.write("| person_id | name | fix | detail |\n|---|---|---|---|\n")
    for pid, name, fx, det in review:
        out.write(f"| {pid} | {name} | {fx} | {json.dumps(det, ensure_ascii=False)[:300].replace('|', '/')} |\n")
print(f"{auto} wrong Wikipedia links cleared, {len(review)} fixes to review")
