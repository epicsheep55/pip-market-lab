"""Break out the one previously grouped incomplete route in each horizon."""
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import count as c


def reason(status):
    if status == "entry unsupported intermediate asset":
        return "unsupported_intermediate_asset_on_entry"
    fallback = c.unavailable(status)
    if fallback == "entry_above_cap":
        c.insist("on entry" in status and "exit quote skipped" in status)
    c.insist(fallback != "other_incomplete")
    return fallback


def read():
    base = json.loads((HERE / "Independent.json").read_bytes())
    c.insist(base == c.measurement())
    rows, _, _ = c.load()
    # Rebuild the affordable starts by raw-integer cross products. Every eligible
    # price at this stage has an explicitly missing conversion rate in this run.
    starts = []
    for v in rows:
        lot = v.quote
        if v.clock >= c.STOP or lot is None or not v.chart:
            continue
        c.insist(lot.unbound)
        if 420000 <= lot.cost <= 800000-c.TWO_FEES and 20*(lot.minimum-c.TWO_FEES) >= 19*lot.cost:
            starts.append(v)
    c.insist(len(starts) == base["anchors"]["inside"]["reviews"])
    wanted = {}
    buckets = {}
    for name, (low,high) in c.WINDOWS.items():
        buckets[name] = Counter()
        outcomes = Counter()
        for s in starts:
            same = [t for t in rows if t.key == s.key and s.clock+low <= t.clock <= s.clock+high]
            if not same:
                outcomes["absent"] += 1
                continue
            selected, *unused = sorted(same, key=lambda v:v.clock)
            c.insist(all(t.clock > selected.clock for t in unused))
            c.insist(selected.cycle > s.cycle)
            if selected.quote is None:
                wanted.setdefault((selected.clock, selected.key), []).append(name)
                outcomes["unusable"] += 1
            else:
                c.insist(selected.quote.units > s.quote.units)
                outcomes["larger"] += 1
        c.insist(dict(outcomes) == {k:v for k,v in base["windows"][name]["results"].items()
                                    if k != "outside_budget"})
    for file in c.PUBLIC.glob("decisions*.jsonl"):
        with file.open("rb") as fh:
            for raw in fh:
                r = json.loads(raw, parse_float=c.Decimal)
                if not c.START <= r["at"] < c.END:
                    continue
                names = wanted.pop((r["at"], c.identify(r)), [])
                for name in names:
                    e = r["evidence"]
                    if e["quote_full"] is True and e["quote_status"] == "verified":
                        c.insist(e["impact_pct"] > 1)
                        issue = "impact_above_one_percent"
                    else:
                        issue = reason(e["quote_status"])
                    buckets[name][issue] += 1
    c.insist(not wanted)
    for label,b in buckets.items():
        broad = dict(b)
        broad["other_incomplete"] = broad.pop("unsupported_intermediate_asset_on_entry")
        c.insist(broad == base["windows"][label]["first_quote_issues"])
    return {"first_quote_issues": buckets,
        "independent_receipt_sha256":sha256((HERE/"Independent.json").read_bytes()).hexdigest(),
        "detail_reader_sha256":sha256(Path(__file__).read_bytes()).hexdigest()}


if __name__ == "__main__":
    c.insist(sys.version_info[:2] == (3,12))
    dst = HERE / "Reasons.json"
    payload = (json.dumps(read(), indent=2, sort_keys=True)+"\n").encode()
    if dst.exists():
        c.insist(dst.read_bytes() == payload)
    else:
        with dst.open("xb") as f:
            f.write(payload)
    print("All first-quote reasons reconciled.")
