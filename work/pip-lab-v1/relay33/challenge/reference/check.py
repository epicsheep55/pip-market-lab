"""PIP-458. Rank published after-cost cash without rescheduling or repricing."""

import csv
import hashlib
import io
import json
from decimal import Decimal as D
from itertools import product
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
KEYS = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
# These plans specify the same $8 start, 42-cent minimum principal, debit capped
# at min(62 cents, 10% of cash), adverse ticks, 0.1% each way and 15% stop.
# A common sizing rule does not imply identical quantities or funded dates.
PLANS = {
    "progress50/ideas/round47/Plan.md": "96b04c5aa701d49e2534c591100390782e3db430aee382ff8420d8225d362f32",
    "relay128/ideas/Plan.md": "2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6",
    "relay128/challenge/Plan.md": "d811d6f03dcc2afed588e3f8c9705eefebb4970ebdca3eddada0341d49e75b30",
}
SUMMARIES = {
    "current": ("progress50/ideas/round47/Summary.csv", "25dd9808a9b2693cde8352287f1898898945711bf35f5adef38801b1e0dc5f9a"),
    "switch": ("relay128/ideas/Summary.csv", "87bb97af0d0bed487aa0f678bdcc5267095ac4d21575fbe172e963cdd5f8ea92"),
    "delayed": ("relay128/challenge/Summary.csv", "175790b830b5ec3c3e9f6659a50a6710acb9553d08b9a84cac36948640370cb7"),
}


def require(ok, reason):
    if not ok:
        raise ValueError(f"PIP-458 mismatch: {reason}")


def locked(name, digest):
    with (LAB / name).open("rb") as stream:
        data = stream.read(65536)
    require(len(data) < 65536 and hashlib.sha256(data).hexdigest() == digest, name)
    return data.decode("utf-8-sig")


def keyed(rows):
    result = {}
    for row in rows:
        key = row["window"], row["feed"], row["micro"]
        require(key not in result, ("duplicate", key))
        result[key] = row
    require(result.keys() == set(KEYS), "incomplete or unexpected groups")
    return result


def verify():
    for path, digest in PLANS.items():
        locked(path, digest)
    data = {name: keyed(csv.DictReader(io.StringIO(locked(*source))))
            for name, source in SUMMARIES.items()}
    shared = json.loads(locked("relay128/operator/Shared.json",
        "5a805c23ca977c6021a2dfbdcdfb651dd4ce387a9976a15e5de6cb1ee4ea57a9"))
    changes = keyed(shared["hold_changes"]["rows"])
    counts = keyed({"window": period, "feed": row["feed"],
                    "micro": str(row["extra_per_side_micro_usd"]), "sales": row[period]}
                   for row in shared["fixed_sales"]["rows"] if row["hours"] == 24
                   for period in ("full", "restart"))
    ranks = []
    for key in KEYS:
        window, feed, micro = key
        days = 487 if window == "full" else 122
        current, switch, delayed = (data[x][key] for x in ("current", "switch", "delayed"))
        require(int(current["days"]) == int(switch["days"]) == days, key)
        require(int(delayed["unavailable"]) == 28, ("delayed first week", key))
        require(int(current["sales"]) == counts[key]["sales"], ("fixed counts", key))
        require(D(switch["delta"]) == D(changes[key]["total_delta"]), ("shared change", key))
        require(current["daily"] == switch["daily"] == delayed["control"], ("daily", key))
        require(current["passive"] == switch["passive"] == delayed["passive"], ("passive", key))
        for row in (current, switch, delayed):
            require(int(row["reviews"]) == 4 * days, ("review count", key))
            require(row["unresolved"] == row["missing"] == "0", ("coverage", key))
            require(D(row["cash"]) - 8 == D(row["net"]) == D(row["gross"]) - D(row["cost"]), key)
        # Both studies repeat PIP-388 as "prior". Compare, never add, these copies.
        for row in (switch, delayed):
            require(row["prior"] == current["cash"] and row["prior_sales"] == current["sales"], key)
            require(D(row["cash"]) - D(current["cash"]) == D(row["delta"]), key)
        cash = {name: cases[key]["cash"] for name, cases in data.items()}
        require(len(set(map(D, cash.values()))) == 3, ("tied ranks", key))
        ranks.append(dict(window=window, feed=feed, micro=micro, **cash,
                          rank=sorted(cash, key=lambda name: D(cash[name]), reverse=True)))
    wins = {name: sum(r["rank"][0] == name for r in ranks) for name in data}
    require(wins == {"switch": 6, "current": 2, "delayed": 0}, "first-place counts")
    require(all(r["rank"].index("switch") < r["rank"].index("delayed") for r in ranks),
            "switch versus delayed")
    return ranks


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
