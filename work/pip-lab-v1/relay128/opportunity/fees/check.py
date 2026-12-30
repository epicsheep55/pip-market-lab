"""PIP-442. Exact accounting on three pinned settled rows, no price replay."""
from csv import DictReader
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[3] / "progress50" / "ideas" / "round61"
PINS = {
    "retest/primary.py": "71584cd4decf225a8e08fbf2cab9ec154cb0630a291a25e7d302320b8cc68b14",
    "reconcile.py": "50a28e87b4971088112464c6ec2de310857730159734775a21cc0af76cfc82ae",
    "check.py": "0838caa38589a3125746c62882fdcceeac6f26db8e9220a23f3a43dad548d9b0",
    "Sales.csv": "fa94f2bb44895c41ae89214f1019a759713cdbb3e629c1076462967cc55fd170",
}
XRP = "2025-08-04T00:00Z"
ZEC = "2025-10-06T00:00Z"
# Quantities, explicit charges, profit after fee credit, remaining price drag.
FIXTURES = {
    (XRP, "0"): (".2051", ".001219904035", "-.018826129", ".001222396"),
    (XRP, "200"): (".2050", ".001619309250", "-.018816950", ".001221800"),
    (ZEC, "200"): (".0037", ".0015251626", "-.0917896", ".001128685"),
}


def require(test, message):
    if not test:
        raise ValueError(message)


def audit(row):
    require(row["exit"] and row["reason"] in ("time", "stop"), "unsettled sale")
    q, b, s, d, c, n, g = (F(row[k]) for k in "units buy sell debit credit net gross".split())
    f = F(row["micro"]) / 1_000_000
    require(min(b, s, q, c) > 0 and F(".42") <= q*b < d <= F(row["cap"]) <= F(".62"),
            "invalid lot")
    require(d - q*b == q*b/1000 + f and q*s - c == q*s/1000 + f, "leg mismatch")
    require(c - d == n, "cash mismatch")
    explicit = (d - q*b) + (q*s - c)
    retained = q*(s - b)
    impact = g - retained
    require(n + explicit == retained and impact >= 0, "expense mismatch")
    require(g - n == explicit + impact, "unbalanced cost attribution")
    return q, explicit, retained, impact


def verify():
    for name, pin in PINS.items():
        require(sha256((SOURCE / name).read_bytes()).hexdigest() == pin, name + " drift")
    selected = {}
    with (SOURCE / "Sales.csv").open(encoding="utf-8-sig", newline="") as source:
        for row in DictReader(source):
            key = row["decision"], row["micro"]
            if row["window"] == "full" and row["feed"] == "kucoin" and key in FIXTURES:
                require(key not in selected, "duplicate fixture")
                selected[key] = row
    require(selected.keys() == FIXTURES.keys(), "lost fixture")
    for key, expected in FIXTURES.items():
        row = selected[key]
        require(audit(row) == tuple(map(F, expected)), "fixture mismatch " + str(key))
        if key[0] == XRP:
            require((row["symbol"], row["reason"], row["exit"]) ==
                    ("XRP", "time", "2025-08-06T01:00Z"), "timed fixture changed")
        else:
            require((row["symbol"], row["reason"], row["exit"]) ==
                    ("ZEC", "stop", "2025-10-07T14:00Z"), "stop fixture changed")
    row = selected[XRP, "200"]
    for bad in (dict(row, units=selected[XRP, "0"]["units"]), dict(row, exit=""),
                dict(row, net=row["gross"]), dict(row, micro="0")):
        try:
            audit(bad)
        except ValueError:
            continue
        raise ValueError("accepted an inconsistent lot")
    _, explicit, retained, impact = audit(row)
    total = F(row["gross"]) - F(row["net"])
    require(total > explicit and total - explicit == impact, "lost price drag")
    require(F(row["net"]) + total + explicit > F(row["gross"]) > retained,
            "double credit fixture failed to separate ceilings")
    return {"settled_fixtures": len(selected), "rejected_mutations": 4}


if __name__ == "__main__":
    print(verify())
