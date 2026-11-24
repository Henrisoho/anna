"""Bulk check: Wikidata death dates (P570) for outreach rows with a Wikidata link that is not flagged as a name-only
mismatch. Writes research/discovery/death_check.csv for review. Read-only; changes nothing else.
"""
import csv, json, os, time, urllib.parse, requests
rows = list(csv.DictReader(open("data/uhnw_outreach.csv")))
wc = json.load(open("research/discovery/wiki_match_check.json")) if os.path.exists("research/discovery/wiki_match_check.json") else {}
ov = json.load(open("research/discovery/identity_overrides.json"))
q = {}
for r in rows:
    pid = r["person_id"]
    if wc.get(pid, "ok") not in ("ok",) or ov.get(pid, {}).get("wikipedia_url") == "":
        continue
    w = r.get("wikidata_url") or ""
    if w:
        q[w.rsplit("/", 1)[-1]] = r
hdr = {"User-Agent": "uhnw-research/0.1 (data quality check)", "Accept": "application/sparql-results+json"}
out = []
ids = list(q)
for i in range(0, len(ids), 150):
    vals = " ".join("wd:" + x for x in ids[i:i + 150])
    sparql = f"SELECT ?p ?d WHERE {{ VALUES ?p {{ {vals} }} ?p wdt:P570 ?d . }}"
    for attempt in range(4):
        r = requests.get("https://query.wikidata.org/sparql", params={"query": sparql}, headers=hdr, timeout=60)
        if r.status_code == 200:
            break
        time.sleep(10 * (attempt + 1))
    for b in r.json()["results"]["bindings"]:
        qid = b["p"]["value"].rsplit("/", 1)[-1]
        row = q[qid]
        out.append({"person_id": row["person_id"], "name": row["name"], "death_date": b["d"]["value"][:10],
                    "wikidata": b["p"]["value"], "source_of_wealth": row["source_of_wealth"], "last_listed_year": row["last_listed_year"]})
    time.sleep(1)
with open("research/discovery/death_check.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["person_id", "name", "death_date", "wikidata", "source_of_wealth", "last_listed_year"])
    w.writeheader(); w.writerows(sorted(out, key=lambda x: x["death_date"], reverse=True))
print(len(q), "checked;", len(out), "have a Wikidata death date")
