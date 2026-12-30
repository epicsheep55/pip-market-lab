"""Historical fields only. No forecast, requote, price substitution or vote generation."""
from pathlib import Path
import runpy

HISTORY = Path(__file__).resolve().parents[2] / "crypto/stop_gap/history.py"


def _clock(record, key):
    """Preserve the microsecond source precision for the wall component."""
    wall, mono = record[key + "_us"], record[key + "_ns"]
    if wall is None and mono is None:
        return None
    return [wall * 1000, mono]


def _side(request, detail):
    side = request["kind"]
    raw, nominal, minimum = detail["amounts"][side]
    return dict(request_raw=request["amount"], input_raw=raw, nominal_raw=nominal,
                minimum_raw=minimum, requested_bps=request["bps"],
                reported_bps=detail[side + "_bps"], impact_pct=detail["impact"].get(side),
                status=request["status"], send=detail["handshakes"][side],
                done=detail["handshakes"][side + "_done"])


def cases():
    """Project three assigned rows and keep the unassigned denominator separate."""
    summary, (_, details, observations, cuts) = runpy.run_path(str(HISTORY))["checked"]()
    requests = {(q["position"], q["slot"], q["kind"]): q
                for q in details["requests"] if q["kind"] in ("entry", "sale")}
    assigned = []
    for diagnostic, detail in zip(details["diagnostics"], details["details"], strict=True):
        if diagnostic["reason"] != "assigned":
            continue
        position, slot = diagnostic["position"], diagnostic["slot"]
        cycle = observations["cycles"][position - 1]
        original = cuts[position - 1]["original"][slot - 1]["original"]
        outcome = cycle["rows"][slot - 1]["attempt"]
        entry = requests[position, slot, "entry"]
        sale = requests.get((position, slot, "sale"))
        assigned.append(dict(
            position=position, slot=slot, coin=original["coin"], pool=original["pool"],
            amount=original["amount"], preflight=original["preflight"],
            method=outcome["method"], bps=outcome["bps"], event=outcome["event"],
            reason=outcome["reason"], entry=_side(entry, detail),
            sale_exists=sale is not None, sale=None if sale is None else _side(sale, detail),
            entry_validated=detail["entry_ok_us"] is not None,
            entry_ok_us=detail["entry_ok_us"], entry_ok_ns=detail["entry_ok_ns"],
            screen=_clock(cycle, "screen"), begin=_clock(detail, "begin"),
            entry_ok=_clock(detail, "entry_ok"), finish=_clock(detail, "finish"),
            review=_clock(cycle, "review"), batch_review=cycle["batch_review"],
            batch_publish=cycle["batch_publish"], fresh_all=detail["fresh_all"],
            price=detail["price"], price_unit=None, usdc_usd=detail["usdc_usd"],
            usdc_usd_unit="USD per USDC", decimals=detail["decimals"],
            source_age_ns=None, earlier_baseline=None, quote_label=None,
            gas_micro=diagnostic["gas_micro"], features=diagnostic["features"],
            flags=diagnostic["flags"], chart_ready=diagnostic["chart_ready"],
            macro_observed=diagnostic["macro_observed"], rug=diagnostic["rug"],
            votes=diagnostic["votes"], yes=diagnostic["yes"], faults=diagnostic["faults"],
        ))
    holds = {k: n for k, n in summary["preconditions"].items() if k != "assigned"}
    return dict(assigned=assigned, other_slots=sum(holds.values()), early_holds=holds,
                selected=summary["selected"], manifest_sha256=summary["manifest_sha256"])
