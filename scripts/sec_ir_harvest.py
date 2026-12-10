"""Harvest company IR / press emails from SEC 8-K press releases (EX-99) for contact-pass people who are SEC insiders.

For each person in research/lanes/contacts/*.jsonl with sec_insider_companies, takes their first listed company,
maps ticker -> CIK, reads the company's latest 8-K exhibits 99.x and pulls emails printed near "investor",
"media", "press" or "contact". Source_url is the sec.gov exhibit itself (published by the company).
No search engines, no guessing. Output: research/out/contacts/lane_sec.jsonl (resumable by person id).
Usage: python3 scripts/sec_ir_harvest.py [max_people]
"""
import glob
import html
import json
import os
import re
import sys
import time
import urllib.request

UA = {"User-Agent": "research-bot admin@example.org"}
# optional slicing for parallel runs: sec_ir_harvest.py <max_people> <slice> <n_slices>
SLICE = int(sys.argv[2]) if len(sys.argv) > 2 else None
NSL = int(sys.argv[3]) if len(sys.argv) > 3 else 1
OUT = "research/out/contacts/lane_sec.jsonl" if SLICE is None else f"research/out/contacts/lane_sec{SLICE}.jsonl"
CACHE = "research/tmp/sec_harvest"
os.makedirs(CACHE, exist_ok=True)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
MAX = int(sys.argv[1]) if len(sys.argv) > 1 else 10**9
last = [0.0]


def get(url, binary=False):
    key = os.path.join(CACHE, re.sub(r"[^A-Za-z0-9]+", "_", url)[-180:])
    if os.path.exists(key):
        return open(key, encoding="utf-8", errors="ignore").read()
    wait = (0.13 * NSL) - (time.time() - last[0])
    if wait > 0:
        time.sleep(wait)
    last[0] = time.time()
    for attempt in range(3):
        try:
            body = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
            text = body.decode("utf-8", "ignore")
            open(key, "w", encoding="utf-8").write(text)
            return text
        except Exception as e:
            if "404" in str(e):
                return ""
            time.sleep(2 + attempt * 3)
    return ""


tickers = {}
for v in json.loads(get("https://www.sec.gov/files/company_tickers.json") or "{}").values():
    tickers[v["ticker"].upper()] = v["cik_str"]

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SKIP_EMAIL = ("sec.gov", "example.", "@x.com", "noreply", "no-reply", "unsubscribe", "privacy", "careers", "jobs@",
              "hr@", "legal@", "broadridge", "computershare", "equiniti", "astfinancial", "continentalstock", "eqi.com", "complian", "ethics", "whistle", "dataprotection", "dpo@", "webmaster")


def company_emails(cik):
    sub = get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    if not sub:
        return []
    r = json.loads(sub)["filings"]["recent"]
    found, seen = [], set()
    n8k = 0
    for i, form in enumerate(r["form"]):
        if form != "8-K" or n8k >= 12 or len(found) >= 3:
            continue
        n8k += 1
        acc = r["accessionNumber"][i].replace("-", "")
        idx = get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/index.json")
        if not idx:
            continue
        for item in json.loads(idx)["directory"]["item"]:
            name = item["name"]
            if not re.search(r"ex-?99|ex99|exhibit99|dex99", name, re.I) or not name.lower().endswith((".htm", ".html", ".txt")):
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{name}"
            text = html.unescape(re.sub(r"<[^>]+>", " ", get(url)))
            text = re.sub(r"\s+", " ", text)
            for m in EMAIL.finditer(text):
                e = m.group(0).rstrip(".")
                if e.lower() in seen or any(s in e.lower() for s in SKIP_EMAIL):
                    continue
                ctx = text[max(0, m.start() - 250):m.start()].lower()
                if re.search(r"invest|^ir[@.]|shareholder", e.lower()):
                    kind = "ir_email"
                elif re.search(r"media|press|communications|public relations", ctx[-120:]):
                    kind = "press_email"
                elif re.search(r"investor|shareholder|stockholder|\bir\b", ctx):
                    kind = "ir_email"
                elif re.search(r"contact", ctx[-120:]):
                    kind = "ir_email" if re.search(r"invest", e.lower()) or e.lower().startswith("ir") else "press_email"
                else:
                    continue
                seen.add(e.lower())
                found.append({"type": kind, "value": e, "source_url": url, "date": r["filingDate"][i]})
            if len(found) >= 3:
                break
    return found


done = set()
for f in glob.glob("research/out/contacts/lane_sec*.jsonl"):
    done |= {json.loads(l)["id"] for l in open(f, encoding="utf-8")}
people = []
for f in sorted(glob.glob("research/lanes/contacts/lane_*.jsonl")):
    for line in open(f, encoding="utf-8"):
        p = json.loads(line)
        if p["sec_insider_companies"] and p["id"] not in done:
            people.append(p)
if SLICE is not None:
    people = [p for p in people if int(p["id"][1:]) % NSL == SLICE]
people = people[:MAX]
comp_cache, hits = {}, 0
with open(OUT, "a", encoding="utf-8") as out:
    for k, p in enumerate(people):
        first = p["sec_insider_companies"].split(";")[0]
        m = re.search(r"\(([A-Z0-9.\-]+)\)", first)
        company = first.split(" (")[0].strip()
        role = first.split(" - ", 1)[1].strip() if " - " in first else ""
        cik = tickers.get(m.group(1).replace(".", "-")) if m else None
        contacts = []
        if cik:
            if cik not in comp_cache:
                comp_cache[cik] = company_emails(cik)
            contacts = comp_cache[cik]
        hits += bool(contacts)
        out.write(json.dumps({
            "id": p["id"], "name": p["name"], "identity_confirmed": "yes", "alive": "unknown",
            "current_role": f"{role}, {company}" if role else company,
            "public_contacts": [{k2: v for k2, v in c.items() if k2 != "date"} for c in contacts],
            "notes": (f"Company IR/press routes for {company} from its 8-K press releases (latest {contacts[0]['date']}); not personal."
                      if contacts else f"No IR/press email found in {company} 8-K exhibits.") + " Source: SEC harvest.",
        }, ensure_ascii=False) + "\n")
        out.flush()
        if k % 50 == 0:
            print(k, len(people), hits, flush=True)
print("done", len(people), "people,", hits, "with contacts")
