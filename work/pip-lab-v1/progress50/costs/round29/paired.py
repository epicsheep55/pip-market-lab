"""Two conditional cost inequalities for a paper quote. No routing or authority."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
ARCHIVED = HERE.parents[1] / "execution/round27/fee_room/rule.py"
if sha256(ARCHIVED.read_bytes()).hexdigest() != "1eb31461b114a442b77ddb55878048df68d796800d9be918d58e0c610f1359be":
    raise ValueError("Review changed cost definition")
expense = run_path(str(ARCHIVED))
validate = run_path(str(HERE / "churn/origins.py"))["validate"]
frontier = run_path(str(HERE / "impulse/frontier.py"))["frontier"]
split = run_path(str(HERE / "distance/splits.py"))["split"]


def sample():
    """Hypothetical neutral price with the two published reference fees and zero rent."""
    terms = dict(principal=500_000, sale_minimum=500_000, rent=0)
    origins = {"rent": "line_rent"}
    for side in ("entry", "exit"):
        terms[side+"_fees"] = dict(network=20_000, priority=0, setup=0, other=0)
        for key in terms[side+"_fees"]:
            origins[side+"."+key] = "line_"+side+"_"+key
    return dict(terms=terms, origins=origins, par=True)


def assess(packet):
    """Use only known additive charges from one exact-lot pair. Do not validate the route."""
    out = dict(status="unresolved", figures=None, reasons=[], synthetic=True,
               verified_trades=0, live_authority=False, source_verified=False)
    if (type(packet) is not dict or set(packet) != {"terms", "origins", "par"}
            or any(type(k) is not str for k in packet)):
        return dict(out, reasons=["packet"])
    if packet["par"] is not True:
        out["reasons"].append("par_required")
    try:
        validate(packet["origins"])
    except ValueError:
        out["reasons"].append("unverified_charge_identity")
    terms = packet["terms"]
    out["reasons"].extend(expense["check"](terms))
    if out["reasons"]:
        return out
    figures = expense["totals"](terms)
    s, e, x, r = terms["sale_minimum"], figures["entry_fee"], figures["exit_fee"], figures["rent"]
    figures.update(frontier(s, e, x, r))
    figures.update(split(s, r))
    recovery = s - e - x
    figures.update(principal=terms["principal"], sale_minimum=s, combined_fees=e+x,
                   net_recovery=recovery, cash_after_entry=8_000_000-figures["debit"],
                   cash_after_pair_before_refund=8_000_000-figures["debit"]+figures["net_minimum"],
                   change_excluding_rent=recovery-terms["principal"])
    if figures["debit"] > 620_000:
        out["reasons"].append("entry_over_cap")
    if 20 * recovery < 19 * terms["principal"]:
        out["reasons"].append("recovery_short")
    out.update(status="outside" if out["reasons"] else "within", figures=figures)
    return out
