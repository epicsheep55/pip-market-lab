"""Separate post-check of lead's repriced records. Never modifies the first challenge."""
import csv
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LEAD = ROOT.parent
SOURCE = {"BTC": "btc", "broad": "majors", "broad_without_ZEC": "no_zec", "solana": "solana"}
CHANGED = ("no_zec", "stress", "early")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(newline="", encoding="ascii") as fp:
        yield from csv.DictReader(fp)


def main():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    release = load(LEAD / "Results.json")["sealed"]
    for name in ("Ledger", "Accounts"):
        require(digest(LEAD / f"{name}.csv") == release[name.lower()]["sha256"], name)
    for receipt in ("Code.json", "Receipt.json", "Freeze.json"):
        for name, expected in load(ROOT / receipt)["sha256"].items():
            require(digest(ROOT / name) == expected, name)
    prior = {}
    for a in rows(ROOT / "Anchors.csv"):
        key = (SOURCE[a["history"]], a["cost"], a["arm"], int(a["sale"]))
        require(key not in prior, "duplicate source")
        prior[key] = a
    require(len(prior) == 2066, "anchors")
    fresh = []
    previous = {}
    matched = 0
    for r in rows(LEAD / "Ledger.csv"):
        if r["variant"] != "full" or r["arm"] not in {"none", "early", "delayed"}:
            continue
        case = (r["source"], r["cost"], r["arm"])
        n = int(r["slot"])
        before, core, peak, slot = previous.get(case, (8_000_000, 0, 8_000_000, 0))
        require((before, core, peak, slot + 1) == tuple(int(r[k]) for k in
                ("before", "prior_core", "prior_peak", "slot")), "broken sequence")
        require(r["status"] == "sale" and before - core == int(r["prior_growth"]), "sale eligibility")
        fee = 6_200 if r["cost"] == "stress" else 3_100
        allowed = min(62, ((before - core) // 10 - 2 * fee) // 10_000) * 10_000
        require(420_000 <= allowed == int(r["stake"]) and allowed + 2 * fee <= 820_000, "budget")
        require(int(r["paid"]) == allowed + fee and int(r["net"]) == int(r["received"]) - int(r["paid"]),
                "net proceeds")
        total = before + int(r["net"])
        high = max(total, peak)
        threshold = {"early": 8_080_000, "delayed": 8_800_000, "none": high}[r["arm"]]
        locked = max(0, high - threshold) // 2
        growth = total - locked
        require((total, growth, locked, high, locked - core) == tuple(int(r[k]) for k in
                ("total", "growth", "core", "peak", "transfer")), "settlement")
        previous[case] = (total, locked, high, n)
        key = (*case, n)
        if key in prior:
            a = prior.pop(key)
            require(datetime.fromisoformat(a["exit_utc"]) == datetime.fromisoformat(r["exit"]), "timestamp")
            for field in ["total", "growth", "core", "transfer", "net", "peak"]:
                require(r[field] == a[{"net": "source_net", "peak": "settled_high"}.get(field, field)], field)
            matched += 1
            continue
        require(case == CHANGED and n == 91 + len(fresh) and n <= 112, "unexpected later row")
        require(n > 91 or allowed == 610_000, "first repriced lot")
        maximum = min(62, (growth // 10 - 2 * fee) // 10_000) * 10_000
        fresh.append(dict(slot=n, close=r["exit"], stake=allowed, net=int(r["net"]),
                          total=total, core=locked, growth=growth, next_max=maximum,
                          after_lot_loss=total - 620_000 - 2 * fee if maximum == 620_000 else None,
                          after_growth_loss=locked, after_shared_loss=0))
    require(not prior and matched == 2066 and len(fresh) == 22 and len(previous) == 24, "coverage")
    summary = {}
    for r in rows(LEAD / "Accounts.csv"):
        case = r["source"], r["cost"], r["arm"]
        if r["variant"] == "full" and case in previous:
            require(previous[case] == tuple(int(r[k]) for k in ("total", "core", "peak", "sales")),
                    "terminal ledger")
            summary[case] = int(r["total"])
    require(summary.keys() == previous.keys(), "terminal coverage")
    result = dict(unit="microdollars", matched_original_anchors=matched, profiles=len(summary),
                  terminal_difference_vs_none=summary[CHANGED] - summary[("no_zec", "stress", "none")],
                  smaller_lots=sum(r["stake"] < 620_000 for r in fresh),
                  impossible_62_shocks=sum(r["after_lot_loss"] is None for r in fresh),
                  new_anchors=fresh, sha256={name: digest(ROOT / name) for name in
                    ["Followup.md", "reconcile.py", "Receipt.json", "../Results.json"]})
    data = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("ascii")
    target = ROOT / "Reconciliation.json"
    if not target.exists() and sys.argv[1:] == ["--seal"]:
        with target.open("xb") as f:
            f.write(data)
    require(target.read_bytes() == data, "follow-up changed")
    print(f"{matched} source anchors matched. {len(fresh)} separate post-checks. "
          f"{result['smaller_lots']} smaller lots, {result['impossible_62_shocks']} unavailable shocks.")
    print(fresh[-1], result["terminal_difference_vs_none"])


if __name__ == "__main__":
    main()
