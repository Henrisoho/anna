"""Make discovery lanes from data/media_footprint.csv: unflagged, screened people not yet in a lane, biggest footprint first.
Usage: python3 research/discovery/make_lanes.py <n_lanes> <per_lane>
"""
import csv, glob, os, sys
n, k = int(sys.argv[1]), int(sys.argv[2])
d = "research/discovery/lanes"
taken = {l.strip() for f in glob.glob(f"{d}/lane_*.txt") for l in open(f) if l.strip()}
sys.path.insert(0, "."); from dealmatch.common import canonical_map
alias = canonical_map()
alias.update({l.strip(): "skip" for l in open("research/discovery/skip_ids.txt") if l.strip()})  # manual skips
rows = [r for r in csv.DictReader(open("data/media_footprint.csv"))
        if not r["skip"] and r["person_id"] not in taken and r["person_id"] not in alias]
rows.sort(key=lambda r: -float(r["media_footprint"]))
start = len(glob.glob(f"{d}/lane_*.txt"))
made = []
for i in range(n):
    chunk = rows[i * k:(i + 1) * k]
    if not chunk: break
    name = f"{d}/lane_{start + i:03d}.txt"
    open(name, "w").write("\n".join(r["person_id"] for r in chunk) + "\n")
    made.append(name)
print("\n".join(made))
