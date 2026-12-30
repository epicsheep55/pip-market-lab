"""Pairwise diagnostics on public price simulation masks. No trading code."""
import csv
from hashlib import sha256
import json

from diagnose import HERE, Row, pair


def review(raw):
    votes = raw["votes"]
    if not len(votes) == 15 or set(votes) - set("YN"):
        raise ValueError("Unsupported or incomplete council")
    passed12 = votes[:2] == "YY" and votes[:12].count("Y") >= 10
    passed15 = votes[:2] == "YY" and votes.count("Y") >= 13
    if (str(int(passed12)) != raw["signal12"] or str(int(passed15)) != raw["signal15"]
            or (passed15 and not passed12)):
        raise ValueError("Mismatched decision")
    return Row("SOL", frozenset(i + 1 for i, v in enumerate(votes) if v == "Y"),
               False, passed15, False), passed12


def measure(block):
    all_rows = [r for r, _ in block]
    eligible = [r for r, flag in block if flag]
    kept = [r for r in eligible if r.passed]
    impact = {}
    for extra in range(13, 16):
        pairs = [pair(all_rows, seat, extra) for seat in range(1, 13)]
        impact[extra] = {
            "vs_shared": pairs,
            "largest_magnitude": max(
                (p for p in pairs if p["phi"] is not None),
                key=lambda p: abs(p["phi"]), default=None),
            "yes_given_12": sum(extra in r.yes for r in eligible),
            "yes_given_15": sum(extra in r.yes for r in kept),
            "lost_if_credit_withheld_at_13": sum(len(r.yes - {extra}) < 13 for r in kept)}
    return {"clocks": len(all_rows), "pass12": len(eligible), "pass15": len(kept),
            "lost": len(eligible) - len(kept), "extra": impact}


if __name__ == "__main__":
    path = HERE.parent / "creative-council" / "decisions.csv"
    with path.open(encoding="utf8", newline="") as f:
        data = list(csv.DictReader(f))
    doc = {"source": "creative-council/decisions.csv", "sha256": sha256(path.read_bytes()).hexdigest(),
           "periods": {period: measure([review(r) for r in data if r["period"] == period])
                       for period in ("dev", "a", "b", "ab", "dec")}}
    (HERE / "council-diagnostic.json").write_text(
        json.dumps(doc, indent=2, allow_nan=False) + "\n", encoding="utf8")
    for seat, impact in doc["periods"]["ab"]["extra"].items():
        print(seat, impact["largest_magnitude"], impact["lost_if_credit_withheld_at_13"])
