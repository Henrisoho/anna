"""Make discovery lanes from data/media_footprint.csv.
Usage: python3 research/discovery/make_lanes.py <n_lanes> <per_lane> [--max-nw 1000] [--order asc|footprint] [--min-footprint 0.1]
Defaults: no net-worth cap, biggest footprint first. Skips flagged people, aliases, manual skips and anyone already in a lane.
--max-nw caps known net worth in US$ millions (people with no figure are excluded when a cap is set).
--order asc sorts by net worth, lowest first.
"""
import argparse, csv, glob, sys
sys.path.insert(0, "."); from dealmatch.common import canonical_map
ap = argparse.ArgumentParser()
ap.add_argument("n", type=int); ap.add_argument("k", type=int)
ap.add_argument("--max-nw", type=float); ap.add_argument("--order", default="footprint")
ap.add_argument("--min-footprint", type=float, default=0)
a = ap.parse_args()
d = "research/discovery/lanes"
taken = {l.strip() for f in glob.glob(f"{d}/lane_*.txt") for l in open(f) if l.strip()}
# anyone with an agent file already has been worked (partial runs go through topup_queue.txt)
taken |= {f.split("/")[-1].split(".")[0] for f in glob.glob("data/sources/*.agent.jsonl")}
alias = canonical_map()
alias.update({l.strip(): "skip" for l in open("research/discovery/skip_ids.txt") if l.strip()})
nwmap = {}
for r in csv.DictReader(open("data/uhnw_outreach.csv")):
    try: nwmap[r["person_id"]] = float(r["latest_net_worth_usd_m"])
    except ValueError: nwmap[r["person_id"]] = None
rows = [r for r in csv.DictReader(open("data/media_footprint.csv"))
        if not r["skip"] and r["person_id"] not in taken and r["person_id"] not in alias
        and float(r["media_footprint"]) >= a.min_footprint]
if a.max_nw is not None:
    rows = [r for r in rows if nwmap.get(r["person_id"]) is not None and nwmap[r["person_id"]] < a.max_nw]
if a.order == "asc":
    rows.sort(key=lambda r: (nwmap.get(r["person_id"]) or 0, -float(r["media_footprint"])))
else:
    rows.sort(key=lambda r: -float(r["media_footprint"]))
import re
start = max([int(m.group(1)) for f in glob.glob(f"{d}/lane_*.txt") if (m := re.fullmatch(r"lane_(\d+)\.txt", f.split("/")[-1]))] + [-1]) + 1
made = []
for i in range(a.n):
    chunk = rows[i * a.k:(i + 1) * a.k]
    if not chunk: break
    name = f"{d}/lane_{start + i:03d}.txt"
    open(name, "w").write("\n".join(r["person_id"] for r in chunk) + "\n")
    made.append(name)
print(f"{len(made)} lanes, {len(rows)} eligible people; first {made[0] if made else '-'} last {made[-1] if made else '-'}")
