"""Field-merge contact-pass results (research/out/contacts/*.jsonl) into data/research_results.jsonl.

Unlike merge_research.py (whole best record wins), this only adds to existing records:
  - public_contacts are appended, de-duplicated by (type, value)
  - current_role is filled if empty
  - alive "no" and identity "uncertain"/"no" are recorded only for people with no existing record,
    or alive "no" when the existing record says "unknown"
  - notes get a "contacts: ..." suffix
Contacts that fail scripts/check_contacts.py (listed in research/out/contacts/rejected.jsonl) are skipped.
Usage: python3 scripts/merge_contacts.py
"""
import glob
import json
import os

RES = "data/research_results.jsonl"
records, order = {}, []
for line in open(RES, encoding="utf-8"):
    r = json.loads(line)
    if r["id"] not in records:
        order.append(r["id"])
    records[r["id"]] = r

rejected = set()
if os.path.exists("research/out/contacts/rejected.jsonl"):
    for line in open("research/out/contacts/rejected.jsonl", encoding="utf-8"):
        x = json.loads(line)
        rejected.add((x["id"], x["value"]))

added = people = new = 0
for f in sorted(glob.glob("research/out/contacts/lane_*.jsonl")):
    for line in open(f, encoding="utf-8"):
        try:
            c = json.loads(line)
        except ValueError:
            continue
        pid = c.get("id")
        if not pid:
            continue
        if pid not in records:
            records[pid] = {"id": pid, "name": c.get("name", ""), "identity_confirmed": c.get("identity_confirmed", ""),
                            "alive": c.get("alive", ""), "current_role": "", "profile": "", "interesting_fact": "",
                            "interesting_fact_source": "", "deep_cut_fact": "", "deep_cut_fact_source": "",
                            "public_contacts": [], "notes": ""}
            order.append(pid)
            new += 1
        r = records[pid]
        if c.get("alive") == "no" and r.get("alive") in ("", "unknown", None):
            r["alive"] = "no"
        if not r.get("current_role") and c.get("current_role"):
            r["current_role"] = c["current_role"]
        have = {(x.get("type"), x.get("value")) for x in r.get("public_contacts") or []}
        n0 = len(have)
        for x in c.get("public_contacts") or []:
            key = (x.get("type"), x.get("value"))
            if x.get("value") and x.get("source_url") and key not in have and (pid, x.get("value")) not in rejected:
                r.setdefault("public_contacts", []).append(x)
                have.add(key)
                added += 1
        if len(have) > n0:
            people += 1
        if c.get("notes") and "contacts:" not in (r.get("notes") or ""):
            r["notes"] = ((r.get("notes") or "") + " | contacts: " + c["notes"]).strip(" |")

with open(RES + ".tmp", "w", encoding="utf-8") as out:
    for pid in order:
        out.write(json.dumps(records[pid], ensure_ascii=False) + "\n")
os.replace(RES + ".tmp", RES)
print(f"{added} contacts added for {people} people ({new} new records)")
