"""One fixed historical extension. Python 3.12, local immutable inputs, no writes."""
from decimal import Decimal as D, ROUND_HALF_EVEN, localcontext
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
import model


def display(row):
    # Normalize just signed zero when rounded to cents, preserving the raw evidence.
    return {k: "0.00" if v == "-0.00" else v for k, v in row.items()}


def omission(r, case, months):
    """Subtract existing paired dollar changes. No retrading, reset or reranking."""
    def pick(key):
        return max((m for m in months if m[key] > 0), key=lambda m: m[key], default=None)

    best = pick("change")
    relative = pick("excess")
    absolute = best["change"] if best else D(0)
    matched = best["excess"] if best else D(0)
    edge = relative["excess"] if relative else D(0)
    net = sum(m["change"] for m in months)
    excess = sum(m["excess"] for m in months)
    return display(dict(span=case["span"], cost=case["cost"], budget_usd=case["budget_usd"],
                        best_month=best["month"] if best else None, best_gain_usd=r.cash(absolute),
                        net_less_best_usd=r.cash(net-absolute), paired_excess_usd=r.cash(excess),
                        passive_change_on_best_usd=r.cash(absolute-matched),
                        excess_less_best_usd=r.cash(excess-matched),
                        best_relative_month=relative["month"] if relative else None,
                        best_relative_usd=r.cash(edge), excess_less_relative_usd=r.cash(excess-edge)))


def calculate():
    r, paths = model.primary()
    cases = [display(path[0]) for path in paths]
    checks = [omission(r, row, months) for row, _, months, _ in paths if row["status"] == "settled"]
    report = dict(
        research_only=True, orders=0, study="Historical Quiet with a trailing turnover ceiling",
        source="Retained Binance USDT daily bars", source_sha256=r.PIN, assets=list(r.SYMBOLS),
        prior_pins_sha256=model.BASE_PIN, protocol_sha256=model.PLAN_PIN,
        coverage=dict(start=str(r.FIRST), end=str(r.LAST), days_each=r.DAYS, bars=r.DAYS*len(r.SYMBOLS),
                      missing_sessions=0, eligible_months=83, late_months=35, reference_asof="2026-12-28",
                      withheld_paths=sum(c["status"]=="withheld" for c in cases),
                      unfunded_paths=sum(c["status"]=="unfunded" for c in cases),
                      old_quiet_withheld=sum(c["controls"]["Quiet"] is None for c in cases)),
        cost_bps_per_side={k:int(v*10000) for k,v in r.COSTS.items()},
        budget_share_pct=10, trailing_days=28, cap_pct_of_minimum_close_times_volume=1,
        simulated_fills=sum(c["simulated_fills"] for c in cases),
        counts_note="Overlapping alternatives. Counts include both modeled sides. No actual orders.",
        cases=cases, followup=checks,
        limits=[
            "Known failure motivated this rule. Same historical prices, surviving coins, overlapping periods.",
            "USDT at dollar parity. Historical access, lot rules, depth, fills and taxes are unverified.",
            "Daily turnover proxy does not guarantee a later sale. Unsupported exits leave outcomes unknown.",
            "Hold is passive with three 10% positions initially. All controls retain their original sizing.",
            "Endpoint gaps use reported cents. Paired subtractions use archived passive 12-decimal changes.",
            "No capital reset, withdrawal, synthetic return for a missing sale, or Solana execution claim.",
            "Unfunded cases have no trading result and are excluded from omission diagnostics."
        ])
    monthly = [{k:format(v,".12f") if isinstance(v,D) else v for k,v in m.items()}
               for _,_,periods,_ in paths for m in periods]
    receipts = {"Primary.json":json.dumps([p[0] for p in paths],indent=2,sort_keys=True)+"\n",
                "Sizing.csv":r.lines([s for _,sizes,_,_ in paths for s in sizes]),
                "Months.csv":r.lines(monthly),
                "Settled.csv":r.lines([s for _,_,_,sales in paths for s in sales])}
    return report, receipts


def run():
    try:
        with localcontext(prec=50,rounding=ROUND_HALF_EVEN):
            return calculate()[0]
    except Exception as exc:
        # An altered or invalid archive must never be converted to cash or zero market return.
        return dict(research_only=True, orders=0, simulated_fills=0, status="input_held",
                    reason=type(exc).__name__, cases=[], followup=[])


def encoded(obj):
    return (json.dumps(obj,ensure_ascii=True,allow_nan=False,separators=(",",":"))+"\n").encode("ascii")


if __name__ == "__main__":
    sys.stdout.buffer.write(encoded(run()))

