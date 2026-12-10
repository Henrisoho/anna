"""Check contact-pass output and write rejects to research/out/contacts/rejected.jsonl.

Rejects a contact if:
  - its source_url is on a banned host (people-search, email-finder, data broker)
  - it is an email and the email (or an [at]/(at) spelling of it) is not on the fetched source page
    (pages that fail to load are listed as "unverified", not rejected)
Usage: python3 scripts/check_contacts.py [lane files...]   (default: all lanes not yet checked)
"""
import glob
import json
import os
import re
import subprocess
import sys

BANNED = ("rocketreach", "zoominfo", "apollo.io", "lusha", "contactout", "signalhire", "hunter.io", "spokeo",
          "whitepages", "beenverified", "truepeoplesearch", "peoplefinders", "radaris", "clearbit", "snov.io",
          "voilanorbert", "skrapp", "leadiq", "seamless.ai", "kaspr", "datanyze", "adapt.io", "uplead",
          "getemail", "emailhippo", "anymailfinder", "findthatlead", "crunchbase.com/person", "theorg.com",
          "contactsout", "salesintel", "6sense", "cognism")
OUT = "research/out/contacts"
done_file = f"{OUT}/checked.txt"
done = set(open(done_file).read().split()) if os.path.exists(done_file) else set()
files = sys.argv[1:] or [f for f in sorted(glob.glob(f"{OUT}/lane_*.jsonl")) if f not in done]
cache = {}


def cfdecode(h):
    k = int(h[:2], 16)
    return "".join(chr(int(h[i:i + 2], 16) ^ k) for i in range(2, len(h), 2))


def page(url):
    if url not in cache:
        try:
            out = subprocess.run(["curl", "-sL", "--max-time", "20", "-A", "Mozilla/5.0", "-w", "\n%{http_code}", url],
                                 capture_output=True, timeout=30).stdout.decode("utf-8", "ignore")
            body, _, code = out.rpartition("\n")
            if body.startswith("%PDF") or url.lower().split("?")[0].endswith(".pdf"):
                raw = subprocess.run(["curl", "-sL", "--max-time", "40", "-A", "Mozilla/5.0", url], capture_output=True, timeout=60).stdout
                if raw.startswith(b"%PDF"):
                    body = subprocess.run(["pdftotext", "-q", "-", "-"], input=raw, capture_output=True, timeout=120).stdout.decode("utf-8", "ignore")
                    code = "200" if body.strip() else "0"
                else:
                    code = "0"
            # blocked or failed pages count as unverified, not rejected
            cache[url] = (body + " " + " ".join(cfdecode(h) for h in re.findall(r'data-cfemail="([0-9a-f]+)"', body))).lower() if code.strip() == "200" else ""
        except Exception:
            cache[url] = ""
    return cache[url]


rej = open(f"{OUT}/rejected.jsonl", "a", encoding="utf-8")
stats = {"ok": 0, "rejected": 0, "unverified": 0}
for f in files:
    for line in open(f, encoding="utf-8"):
        try:
            c = json.loads(line)
        except ValueError:
            continue
        for x in c.get("public_contacts") or []:
            v, src = (x.get("value") or "").strip(), x.get("source_url") or ""
            reason = ""
            if any(b in src.lower() or b in v.lower() for b in BANNED):
                reason = "banned host"
            elif re.match(r"(email|name|firstname|first\.last|yourname|user|someone|xxx)@", v.lower()) or "example." in v.lower():
                reason = "placeholder email"
            elif "@" in v and not v.startswith("@") and "email" in (x.get("type") or ""):
                p = page(src)
                if not p:
                    stats["unverified"] += 1
                    continue
                user, _, dom = v.lower().partition("@")
                spellings = [v.lower(), f"{user}[at]{dom}", f"{user} [at] {dom}", f"{user}(at){dom}",
                             f"{user} (at) {dom}", f"{user} at {dom}", f"{user}&#64;{dom}", f"{user}%40{dom}"]
                import html as _html
                p2 = _html.unescape(p)
                # PDFs often drop unmapped fi/fl/ff ligature glyphs (sofi.com -> "so .com")
                for lig in ("ffi", "ffl", "fi", "fl", "ff"):
                    if lig in v.lower():
                        spellings.append(v.lower().replace(lig, " "))
                        spellings.append(v.lower().replace(lig, ""))
                if not any(s in p or s in p2 for s in spellings) and not re.search(re.escape(user) + r"\W{0,7}at\W{0,7}" + re.escape(dom.split(".")[0]), p):
                    reason = "email not on source page"
            if reason:
                stats["rejected"] += 1
                rej.write(json.dumps({"id": c.get("id"), "value": v, "source_url": src, "reason": reason, "lane": f}) + "\n")
            else:
                stats["ok"] += 1
    with open(done_file, "a") as d:
        d.write(f + "\n")
print(stats)
