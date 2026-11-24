import csv, json, os, re, time, unicodedata
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = yaml.safe_load(open(os.path.join(ROOT, "dealmatch", "config.yaml")))


def path(key):
    p = CFG["paths"][key]
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def people():
    return list(csv.DictReader(open(path("outreach"), encoding="utf-8")))


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s).split()


def log(person_id, stage, **kw):
    with open(path("run_log"), "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "person_id": person_id, "stage": stage, **kw}) + "\n")


def skip_reason(r):
    import json as _j
    ov_p = os.path.join(ROOT, "research/discovery/identity_overrides.json")
    ov = _j.load(open(ov_p)).get(r["person_id"], {}) if os.path.exists(ov_p) else {}
    if ov.get("deceased"):
        return "deceased " + ov["deceased"]
    if ov.get("deceased_reported"):
        return "reported deceased " + ov["deceased_reported"] + " (unverified)"
    if re.search(CFG["skip_if_notes_match"], r.get("research_notes", ""), re.I) or "identity uncertain" in r.get("research_status", ""):
        return "flagged in research_notes"
    return ""


def _nw(r):
    try: return float(r["latest_net_worth_usd_m"])
    except ValueError: return 0.0


def canonical_map(rows=None):
    """alias person_id -> canonical person_id for rows that share a Wikipedia article and look like the same person
    (net worth within 3x, one figure missing, or same surname and first initial on a rich list). Canonical = row with the most data."""
    import collections
    rows = rows or people()
    g = collections.defaultdict(list)
    for r in rows:
        if r["wikipedia_url"]:
            g[r["wikipedia_url"]].append(r)
    out = {}
    for grp in g.values():
        if len(grp) < 2:
            continue
        grp.sort(key=lambda r: (r["research_status"].startswith("researched"), bool(r["forbes_profile_url"]),
                                bool(r["public_contact"]), _nw(r)), reverse=True)
        best = grp[0]
        for r in grp[1:]:
            a, b = _nw(r), _nw(best)
            na, nb = norm(r["name"]), norm(best["name"])
            same_name = (na and nb and na[-1] == nb[-1] and na[0][0] == nb[0][0]
                         and r["net_worth_source"] != "SEC insider holdings")
            if not a or not b or max(a, b) <= 3 * min(a, b) or same_name:
                out[r["person_id"]] = best["person_id"]
    return out
