"""Stage 0: identity card per person, used to accept or reject every later source.
Usage: python3 -m dealmatch.stage0_identity
Writes data/identity/{person_id}.json
"""
import json, os, re
from dealmatch.common import people, path, norm

STOP = set("""and the of co inc ltd llc plc corp corporation group holdings holding company companies technology technologies
investments investment capital partners founder cofounder chairman chairwoman ceo president director executive chief officer
private public diversified family various real estate trust fund management global international industries limited sa ag
nv gmbh spa bank media energy services new former vice board member chair senior managing principal emeritus
software health care retail fashion finance telecom manufacturing food beverage logistics""".split())


def org_terms(r):
    text = " ".join([r["source_of_wealth"], r["sec_insider_companies"], r["title_and_organization"], r["current_role"]])
    terms = []
    for chunk in re.split(r"[,;|/()]| and | at ", text):
        toks = [t for t in norm(chunk) if t not in STOP and len(t) > 2 and not t.isdigit()]
        if toks:
            terms.append(" ".join(toks[:3]))
    seen, out = set(), []
    for t in terms:
        for w in t.split():
            if w not in seen:
                seen.add(w); out.append(w)
    return out[:12]


def variants(r):
    n = r["name"].strip()
    toks = n.split()
    v = {n}
    if len(toks) >= 3:                       # drop middle names / initials: "William H. Gates III" -> "William Gates"
        core = [t for t in toks if not re.fullmatch(r"[A-Z]\.?|I+|Jr\.?|Sr\.?|III|II|IV", t)]
        if len(core) >= 2:
            v.add(f"{core[0]} {core[-1]}")
    if r["name_chinese"]:
        v.add(r["name_chinese"])
    return sorted(v)


def card(r):
    return {
        "person_id": r["person_id"], "name": r["name"], "variants": variants(r),
        "org_terms": org_terms(r), "country": r["country"], "home_city": r["home_city"], "age": r["age"],
        "education": r["education"], "current_role": r["current_role"] or r["title_and_organization"],
        "source_of_wealth": r["source_of_wealth"], "industry": r["industry"],
        "wikidata_url": r["wikidata_url"], "wikipedia_url": r["wikipedia_url"],
        "associates": [],                    # filled by the discovery agents (cofounders, spouse, family who are public, staff)
    }


if __name__ == "__main__":
    from dealmatch.common import canonical_map
    d = path("identity_dir"); os.makedirs(d, exist_ok=True)
    rows = people(); alias = canonical_map(rows)
    extra = {}
    for r in rows:
        if r["person_id"] in alias:
            extra.setdefault(alias[r["person_id"]], []).append(r)
    import json as _j
    ov = _j.load(open("research/discovery/identity_overrides.json")) if os.path.exists("research/discovery/identity_overrides.json") else {}
    wcheck = _j.load(open("research/discovery/wiki_match_check.json")) if os.path.exists("research/discovery/wiki_match_check.json") else {}
    n = 0
    for r in rows:
        p = os.path.join(d, r["person_id"] + ".json")
        old = json.load(open(p)) if os.path.exists(p) else {}
        c = card(r)
        c["associates"] = old.get("associates", [])
        c["alias_of"] = alias.get(r["person_id"], "")
        # Wikipedia links that enrichment matched by name only are unverified until a source confirms them
        c["wikipedia_check"] = wcheck.get(r["person_id"], "ok" if c["wikipedia_url"] else "")
        for k, v in ov.get(r["person_id"], {}).items():
            c[k] = v
        if r["person_id"] in ov:
            c["wikipedia_check"] = "overridden"
        c["alias_ids"] = [x["person_id"] for x in extra.get(r["person_id"], [])]
        for x in extra.get(r["person_id"], []):
            c["variants"] = sorted(set(c["variants"]) | set(variants(x)))
            c["org_terms"] = c["org_terms"] + [t for t in org_terms(x) if t not in c["org_terms"]]
        json.dump(c, open(p, "w"), ensure_ascii=False, indent=1)
        n += 1
    print(f"{n} identity cards -> {d}")
