"""Read-only costs for a single quoted round trip. Never an entry signal."""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, localcontext

from agents.common import number
from agents.proof import count, quote_problem, quoted_costs
from core.limits import MAX_ENTRY
from core.models import Candidate, Plan


_BASIS = {"entry_raw", "return_raw", "gas_usd"}
_PUBLIC = {"loss_pct", "recovery_pct", "fees_usd", "net_usd", "rent_included", "usdc_price"}


def _summary(c: Candidate, p: Plan) -> dict:
    """Values in USD and percentage points, before any account rent.

    Both minima already include swap charges and slippage. Network costs
    stay fixed when solving for the first atomic USDC amount that breaks even.
    Recovery measures a change in the gross resale quote, not a token price
    forecast or a percentage of the initial debit.
    """
    with localcontext(prec=96):
        debit, net, fees = quoted_costs(c, p)
        rate = Decimal(1) if c.quote_usdc_price is None else Decimal(str(c.quote_usdc_price))
        with localcontext(rounding=ROUND_CEILING):
            target = ((debit + fees) / min(1, rate)).to_integral_value()
        extra = max(Decimal(0), target - c.return_quote_raw)
        return {
            "loss_pct": float(100 * (debit - net) / debit),
            "recovery_pct": float(100 * extra / c.return_quote_raw),
            "fees_usd": float(fees / 1_000_000),
            "net_usd": float(net / 1_000_000),
            "rent_included": False,
            "usdc_price": c.quote_usdc_price,
        }


def cost_preview(c: Candidate, p: Plan, now: float) -> dict:
    """Attach only a complete size-bound measurement to the scan record."""
    with localcontext(prec=96):
        if (not isinstance(c, Candidate) or c.source != "live" or not isinstance(p, Plan)
                or not number(now) or not number(p.amount, 1e-6, float(MAX_ENTRY))
                or not number(p.gas_usd, 0, .10) or quote_problem(c, p, now)):
            return {}
        return {"cost_preview": {
            **_summary(c, p), "entry_raw": c.entry_quote_raw,
            "return_raw": c.return_quote_raw, "gas_usd": p.gas_usd,
        }}


def project_cost(row: dict) -> dict:
    """Recompute saved scanner arithmetic and publish only six scalar fields."""
    if (not isinstance(row, dict) or row.get("source") != "live"
            or row.get("reference_only") is not False or row.get("quote_coverage") is not True
            or not number(row.get("amount"), 1e-6, float(MAX_ENTRY))):
        return {}
    saved = row.get("cost_preview")
    if type(saved) is not dict or saved.keys() != _BASIS | _PUBLIC:
        return {}
    entry, returned = saved["entry_raw"], saved["return_raw"]
    rate, gas = saved["usdc_price"], saved["gas_usd"]
    if (not count(entry, 1, 2**64 - 1) or not count(returned, 1, 2**64 - 1)
            or not number(gas, 0, .10) or (rate is not None and not number(rate, .995, 1.005))
            or saved["rent_included"] is not False
            or any(type(saved[k]) not in (float, int)
                   for k in ("loss_pct", "recovery_pct", "fees_usd", "net_usd"))):
        return {}
    with localcontext(prec=96):
        if Decimal(str(row["amount"])) * 1_000_000 != entry:
            return {}
        # Only the numeric basis is retained in status snapshots. Reuse the
        # same quote arithmetic without copying untrusted strings or payloads.
        basis = Candidate("", "", 0, 0, entry_quote_raw=entry, return_quote_raw=returned,
                          quote_usdc_price=rate)
        display = _summary(basis, Plan(row["amount"], 0, gas))
        if any(saved[k] != value for k, value in display.items()):
            return {}
        return {"cost_preview": display}
