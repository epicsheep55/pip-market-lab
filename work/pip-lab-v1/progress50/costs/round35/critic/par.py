"""Separate adversarial relaxation. Hold each archived quantity and SOL rate fixed."""
from decimal import Decimal as D, localcontext
import json
from pathlib import Path


def check():
    root = Path(__file__).resolve().parents[3] / "steps" / "size"

    def load(name):
        return json.loads((root / name).read_text(encoding="utf-8"), parse_float=D)

    control = load("Agreement.json")
    archive = load("Conditional.json")
    quotes = load("Prices.json")
    rents = {r["size"]: r["lamports"] for r in load("Rents.json")["records"]}
    rows = archive["rows"]
    assert len(rows) == control["cases"] == 24
    assert sum(r["possible"] for r in rows) == control["possible"] == archive["possible"]
    assert len({(r["capital_cents"], r["tier_bps"], r["size"], r["bridge"]) for r in rows}) == 24

    with localcontext() as ctx:
        ctx.prec = 90
        unit = D(quotes["sol"]["price"]) / 1000
        spot = D(quotes["usdc"]["price"])
        assert D("0.995") <= spot <= D("1.005")
        blocked = []
        lower_fee_blocked = 0
        for r in rows:
            q = D(r["principal"])
            lamports = rents[r["size"]] + r["bridge"] * rents[165]
            assert lamports == r["rent_lamports"]
            locked = lamports * unit
            assert locked == D(r["deposit"]) * 1_000_000

            def room(rate, entry, exit_cost):
                debit = q * max(rate, D(1)) + locked + entry * unit
                mark = q * D("0.97") * min(rate, D(1)) - exit_cost * unit
                return mark - debit * D("0.85")

            baseline = room(spot, 50_000, 50_000)
            assert baseline == D(r["margin"]) * 1_000_000
            assert (baseline > 0) == r["possible"]
            lower_fee_blocked += room(spot, 21_000, 50_000) <= 0
            if baseline > 0:
                continue
            # Below par, proceeds increase with rate while principal cost stays
            # fixed. Above par, proceeds stay fixed while principal cost rises.
            # Thus par maximizes room over the entire band. No rent is returned.
            best = room(D(1), 0, 0)
            assert best == D("0.12") * q - D("0.85") * locked
            assert best > max(room(D("0.995"), 0, 0), room(D("1.005"), 0, 0))
            blocked.append((best, r))

        closest, row = max(blocked, key=lambda pair: pair[0])
        return {
            "archived_quantities": len(rows),
            "blocked_at_50000": len(blocked),
            "blocked_at_21000": lower_fee_blocked,
            "originally_blocked_still_blocked_at_par_zero_fees": sum(m <= 0 for m, _ in blocked),
            "originally_blocked_now_positive": sum(m > 0 for m, _ in blocked),
            "closest_ties": sum(m == closest for m, _ in blocked),
            "best_usdc": "1",
            "sol": quotes["sol"]["price"],
            "closest_signed_margin_microdollars": format(closest, "f"),
            "closest_signed_margin_dollars": format(closest / 1_000_000, "f"),
            **{f"closest_{k}": row[k] for k in
               ("capital_cents", "tier_bps", "size", "bridge", "principal", "rent_lamports")},
        }
