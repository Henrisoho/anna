"""Build contact-pass lanes: everyone in data/uhnw_outreach.csv with no public_contact.

Order: people with a discovery profile (data/sources/<id>.agent.jsonl) first, then everyone else; each group by
ascending net worth. Skips people already in a contact lane, and people reported deceased.
Reputation flags do not exclude anyone.
Usage: python3 scripts/build_contact_lanes.py [lane_size=25]
"""
import csv
import glob
import json
import os
import sys

SIZE = int(sys.argv[1]) if len(sys.argv) > 1 else 25
LANE_DIR = "research/lanes/contacts"
os.makedirs(LANE_DIR, exist_ok=True)

dead = set()
ov = json.load(open("research/discovery/identity_overrides.json", encoding="utf-8"))
dead |= {k for k, v in ov.items() if v.get("deceased") or v.get("deceased_reported")}
for r in csv.DictReader(open("research/discovery/death_check.csv", encoding="utf-8")):
    if r.get("death_date"):
        dead.add(r["person_id"])

already = set()
for f in glob.glob(f"{LANE_DIR}/lane_*.jsonl"):
    for line in open(f, encoding="utf-8"):
        already.add(json.loads(line)["id"])

KEEP_TYPES = {"social_account", "newsletter", "own_site", "own_writing", "philanthropy", "about"}


def known_urls(pid):
    f = f"data/sources/{pid}.agent.jsonl"
    if not os.path.exists(f):
        return [], ""
    urls, note = [], ""
    for line in open(f, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("done"):
            note = r.get("notes", "")
        if r.get("type") in KEEP_TYPES and r.get("identity_confidence") in ("high", "medium") and r.get("url"):
            if r["url"] not in urls:
                urls.append(r["url"])
    return urls[:8], note


def nw(r):
    try:
        return float(r["latest_net_worth_usd_m"])
    except ValueError:
        return 0.0


rows = [r for r in csv.DictReader(open("data/uhnw_outreach.csv", encoding="utf-8"))
        if not r["public_contact"].strip() and r["person_id"] not in dead and r["person_id"] not in already]
profiled = {os.path.basename(f).split(".")[0] for f in glob.glob("data/sources/*.agent.jsonl")}
rows.sort(key=lambda r: (r["person_id"] not in profiled, nw(r)))

existing = [int(os.path.basename(f)[5:8]) for f in glob.glob(f"{LANE_DIR}/lane_*.jsonl")]
n = max(existing) + 1 if existing else 0
made = 0
for i in range(0, len(rows), SIZE):
    with open(f"{LANE_DIR}/lane_{n:03d}.jsonl", "w", encoding="utf-8") as out:
        for r in rows[i:i + SIZE]:
            urls, _ = known_urls(r["person_id"])
            out.write(json.dumps({
                "id": r["person_id"], "name": r["name"], "name_chinese": r["name_chinese"],
                "country": r["country"], "net_worth_usd_m": r["latest_net_worth_usd_m"],
                "source_of_wealth": r["source_of_wealth"],
                "company_hint": r["title_and_organization"], "title_hint": r["current_role"],
                "sec_insider_companies": r["sec_insider_companies"],
                "forbes_profile_url": r["forbes_profile_url"], "wikipedia_url": r["wikipedia_url"],
                "wikidata_url": r["wikidata_url"], "known_urls": urls,
            }, ensure_ascii=False) + "\n")
    n += 1
    made += 1
print(f"{len(rows)} people, {made} lanes, {sum(r['person_id'] in profiled for r in rows)} profiled")
