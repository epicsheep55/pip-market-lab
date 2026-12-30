"""Read one retained indicative reversal. Monetary values are integer microdollars."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {"steps/window/Rows.json": "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"}


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _integer(value):
    return type(value) is int and value >= 0


def _scenario(principal, back, fee):
    _require(all(map(_integer, (principal, back, fee))) and principal > 0, "Unknown or invalid amount")
    minimum = (95 * principal + 99) // 100
    charges = 2 * fee
    net_return = back - charges
    return dict(fee_per_side=fee, total_charges=charges, required_back=minimum + charges,
                net_return=net_return, recovery_margin=net_return - minimum,
                meets_recovery=net_return >= minimum, break_even_back=principal + charges,
                net_change=net_return - principal, profitable=net_return > principal)


def _complete(row):
    return (row.get("quote") is True and row.get("confirmed") is True
            and row.get("covered") is True and row.get("exit_skipped") is False
            and all(_integer(row.get(k)) for k in ("principal","amount","back","fee","threshold","ceiling"))
            and row["amount"] == row["principal"] > 0 and row["back"] > 0)


def _measure(row):
    _require(_complete(row), "No complete measured quote")
    principal, back, fee = row["principal"], row["back"], row["fee"]
    recorded = _scenario(principal, back, fee)
    zero = _scenario(principal, back, 0)
    _require(recorded["required_back"] == row["threshold"], "Threshold mismatch")
    ceiling = zero["recovery_margin"] // 2
    _require(ceiling == row["ceiling"], "Equal-fee ceiling mismatch")
    return dict(row_index=row["i"], principal=principal, back=back, recovery_floor=zero["required_back"],
                recorded_shortfall=max(0, -recorded["recovery_margin"]),
                equal_fee_ceiling=ceiling, recorded=recorded, zero_fee=zero)


def proof():
    name, pin = next(iter(SOURCES.items()))
    path = ROOT / name
    _require(path.resolve() == path, "Unexpected source path")
    raw = path.read_bytes()
    _require(sha256(raw).hexdigest() == pin, "Changed window summary")
    rows = json.loads(raw)
    priced = [r for r in rows if _complete(r)]
    excluded = [r for r in rows if not _complete(r)]
    _require(len(rows) == 179 and len(priced) == 1, "Changed measured coverage")
    _require(all(r["quote"] is False and r["amount"] is None and r["back"] is None
                 and r["ceiling"] is None for r in excluded), "Unexpected incomplete observation")
    row, = priced
    report = _measure(row)
    return dict(unit="microdollars", rows=len(rows), measured=len(priced), excluded=len(excluded),
                **report, verified_trades=0, live_authority=False,
                scope="One indicative quote. Recovery tests 95% of principal after the modeled pair of fees. Profit requires more than 100%. No settlement or approval follows.")
