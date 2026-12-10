"""Verify snippet-only IR/press email leads against SEC full-text search.

Agents note company IR/press emails they saw only in search snippets (not raw page text), often because
IR sites block curl. This script takes rows in research/out/contacts/lane_NNN.jsonl that have no contact,
pulls emails mentioned in their notes, and looks each one up in SEC EDGAR full-text search. If the email is
printed in a company filing (8-K press release etc.) it is recorded with that filing as source_url.

Skips rows whose notes say the person left the company, and named-person addresses unless the filing text
right before the address says investor/media/press.
Output: research/out/contacts/lane_secleads.jsonl. Generic UA only.
Usage: python3 scripts/sec_verify_leads.py
"""
import glob
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "research-bot admin@example.org"}
OUT = "research/out/contacts/lane_secleads.jsonl"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
LEFT = re.compile(r"\b(left|former|formerly|no longer|departed|retired|stepped down|resigned|ex-|acquired|delisted|defunct|ceased|merged|wound down|bankrupt)\b", re.I)
FREE = ("gmail.", "yahoo.", "hotmail.", "outlook.", "icloud.", "aol.", "proton", "qq.com", "163.com")
ROLE_IR = re.compile(r"(^|[._-])(ir|investor|investors|investorrelations|investor[._-]?relations|shareholder)", re.I)
ROLE_PR = re.compile(r"(^|[._-])(press|media|pr|news|comms|communications|corpcomm|mediarelations|publicrelations)", re.I)
last = [0.0]


def get(url):
    wait = 0.25 - (time.time() - last[0])
    if wait > 0:
        time.sleep(wait)
    last[0] = time.time()
    for attempt in range(3):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read().decode("utf-8", "ignore")
        except Exception as e:
            if "404" in str(e):
                return ""
            time.sleep(2 + attempt * 3)
    return ""


done = set()
if os.path.exists(OUT):
    for line in open(OUT, encoding="utf-8"):
        done.add(json.loads(line)["id"])

have = set()
rows = []
for f in sorted(glob.glob("research/out/contacts/lane_*.jsonl")):
    for line in open(f, encoding="utf-8"):
        try:
            c = json.loads(line)
        except ValueError:
            continue
        if c.get("public_contacts"):
            have.add(c.get("id"))
        elif "secleads" not in f:
            rows.append(c)

out = open(OUT, "a", encoding="utf-8")
checked = found = 0
for c in rows:
    pid = c.get("id")
    if not pid or pid in have or pid in done:
        continue
    notes = c.get("notes") or ""
    if LEFT.search(notes) or c.get("alive") == "no" or c.get("identity_confirmed") == "no":
        continue
    contacts = []
    for e in dict.fromkeys(m.strip(".") for m in EMAIL.findall(notes)):
        el = e.lower()
        user, _, dom = el.partition("@")
        if any(x in dom for x in FREE) or "example" in dom or dom.endswith("sec.gov"):
            continue
        role = "ir_email" if ROLE_IR.search(user) else "press_email" if ROLE_PR.search(user) else None
        checked += 1
        q = urllib.parse.quote(f'"{e}"')
        try:
            hits = json.loads(get(f"https://efts.sec.gov/LATEST/search-index?q={q}") or "{}").get("hits", {}).get("hits", [])
        except ValueError:
            hits = []
        hits.sort(key=lambda h: h["_source"].get("file_date", ""), reverse=True)
        for h in hits[:3]:
            adsh, _, fname = h["_id"].partition(":")
            cik = (h["_source"].get("ciks") or ["0"])[0].lstrip("0")
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}"
            body = get(url)
            text = re.sub(r"<[^>]+>", " ", body)
            import html
            text = html.unescape(text)
            i = text.lower().find(el)
            if i < 0:
                continue
            ctx = text[max(0, i - 300):i].lower()
            r = role or ("ir_email" if "investor" in ctx else "press_email" if ("media" in ctx or "press" in ctx) else None)
            if not r:
                break
            contacts.append({"type": r, "value": e, "source_url": url})
            break
    if contacts:
        found += 1
        out.write(json.dumps({"id": pid, "name": c.get("name", ""), "identity_confirmed": c.get("identity_confirmed", "uncertain"),
                              "alive": c.get("alive", "unknown"), "current_role": c.get("current_role", ""),
                              "public_contacts": contacts,
                              "notes": "Company IR/press email seen in a search snippet by the contact pass, confirmed printed in an SEC filing. Source: SEC lead check."},
                             ensure_ascii=False) + "\n")
        out.flush()
print({"emails_checked": checked, "people_with_contact": found})
