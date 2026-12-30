"""PIP-446 fixed 24-hour control. Verify published summaries only, with no replay."""

import csv
import hashlib
import io
import json
from decimal import Decimal as D
from pathlib import Path


IDEAS = Path(__file__).resolve().parents[3] / "progress50" / "ideas"
LOCK = {
    "round61/Durations.csv": "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc",
    "round47/Summary.csv": "25dd9808a9b2693cde8352287f1898898945711bf35f5adef38801b1e0dc5f9a",
    "round47/Accounts.csv": "d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
}
# Independent constants. Costs in microdollars per side, balances in dollars.
FIELDS = ("reviews", "nominations", "busy", "late", "refused_close", "refused_open",
          "sales", "stops", "restart_repeated")
COUNTS = {
    ("full", "kucoin"):     (1948, 640, 260, 3, 228, 1, 148, 1, 0),
    ("full", "binance"):    (1948, 635, 257, 3, 230, 2, 143, 1, 0),
    ("restart", "kucoin"):  (488, 150, 36, 3, 88, 0, 23, 0, 23),
    ("restart", "binance"): (488, 147, 31, 3, 88, 0, 25, 0, 25),
}
CASH = {
    ("full", "kucoin", "0"):       "8.779435792130",
    ("full", "kucoin", "200"):     "8.716455158158",
    ("full", "binance", "0"):      "8.342519382106",
    ("full", "binance", "200"):    "8.281526650420",
    ("restart", "kucoin", "0"):    "8.043425485281",
    ("restart", "kucoin", "200"):  "8.034202613824",
    ("restart", "binance", "0"):   "8.037171327089",
    ("restart", "binance", "200"): "8.027141252573",
}


def require(condition, context):
    if not condition:
        raise ValueError(f"24h control disagreement: {context}")


def published(name):
    with (IDEAS / name).open("rb") as src:
        data = src.read(16384)
    require(len(data) < 16384 and hashlib.sha256(data).hexdigest() == LOCK[name], name)
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    if name == "round61/Durations.csv":
        require(len(rows) == 24, name)
        rows = [r for r in rows if r["hours"] == "24"]
        require(all(r["strategy"] == "PIP-388" for r in rows), "original exit rule")
    by_key = {(r["window"], r["feed"], r["micro"]): r for r in rows}
    require(len(rows) == len(CASH) and by_key.keys() == CASH.keys(), name)
    return by_key


def verify():
    """Return the eight checked 24h rows with their PIP-388 review counts."""
    controls = published("round61/Durations.csv")
    original = published("round47/Summary.csv")
    accounts = published("round47/Accounts.csv")
    checked = []
    for key, amount in CASH.items():
        r, s, a = controls[key], original[key], accounts[key]
        require(tuple(int(s[f]) for f in FIELDS) == COUNTS[key[:2]], (key, "counts"))
        require(sum(int(s[f]) for f in FIELDS[2:7]) == int(s["nominations"]), key)
        for other in (s, a):
            for field in ("sales", "stops", "cash", "passive", "no_best", "no_asset",
                          "gross", "cost", "no_zec"):
                require(D(other[field]) == D(r[field]), (key, field))
            for field in ("missing", "unresolved", "outstanding_debit"):
                require(D(other[field]) == 0, (key, field))
        require(a["problem"] == "" and a["remaining_cash"] == r["cash"] == amount, key)
        require(all(a[f] == s[f] for f in ("refused_close", "refused_open")), key)
        require(a["control"] == r["daily"] == s["daily"], (key, "daily benchmark"))
        require(D(r["fixed"]) == 2 * D(key[2]) * int(r["sales"]) / 1_000_000, key)
        require(D(r["cost"]) == D(r["other_cost"]) + D(r["fixed"]), key)
        require(D(r["gross"]) - D(r["cost"]) == D(r["net"]) == D(amount) - 8, key)
        require(r["empty_months"] == s["months_no_sale"] == "0", key)
        require(r["no_month"] == s["no_month"], key)
        if key[0] == "full":
            require(D(amount) < D(r["daily"]) and r["passed"] == "0", key)
            require((D(r["no_zec"]) < 8) == (key[1] == "kucoin"), key)
        else:
            require(s["new_best_symbol"] == "XRP" and s["best_month"] == "2026-08", key)
            require(max(D(r["no_best"]), D(r["no_month"])) < 8, key)
        # Keep the duration's 24 hours distinct from the original calendar's hour count.
        checked.append({**s, **r, "calendar_hours": s["hours"],
                        "blank": str(int(s["reviews"]) - int(s["nominations"]))})
    return checked


if __name__ == "__main__":
    rows = verify()
    counts = {f: sum(int(row[f]) for row in rows)
              for f in (*FIELDS, "blank", "missing", "unresolved", "outstanding_debit")}
    print(json.dumps({"published_24h": len(rows), "account_counts": counts,
                      "cash": {"/".join(k): v for k, v in CASH.items()}}, sort_keys=True))
