"""Compare published PIP-52 numbers with the reviewer's fixed rational model."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from fractions import Fraction
from math import floor


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
M = run_path(str(HERE / "rebuild.py"))
need = M["need"]
scale = M["MICRO"]
rate = M["RATE"]
counts = Counter()


def compare(value, expected, context):
    if value != expected or isinstance(value, bool) != isinstance(expected, bool):
        raise ValueError((context, value, expected))
    counts[context[0]] += 1


def document(name):
    data = (ROOT / name).read_bytes()
    sources[name] = sha256(data).hexdigest()
    return json.loads(data)


def grid(rows):
    table = {r["id"]:r for r in rows}
    need(len(rows) == len(table) == 48, "cell identities")
    reasons = Counter()
    passed = Counter()
    model = {}
    for g in M["grid"]():
        key = f'{g["kind"]}-{g["size"]}-{g["plan"]}-{g["setup"]}'
        actual = table[key]
        model[key] = g
        target = dict(schedule=g["kind"], size=g["size"], plan=g["plan"], setup=g["setup"],
                      principal=g["ticket"], entry_rent=g["held"]/rate, exit_rent=g["deferred"]/rate,
                      fee=g["fee"]/rate, impact=20 if g["kind"] == "standard" else 100, bought=g["units"],
                      reverse=g["reverse"], opening=g["basis"]*scale, margin100=100*g["margin"]*scale,
                      nominal_reverse=g["nominal_reverse"], unmeasured_ceiling=floor(820000-5050000*rate),
                      measured_ceiling=floor(820000-(50000+M["BRIDGE"]+M["RENT"][g["size"]])*rate))
        for field, value in target.items():
            compare(actual[field], value, ("opening", key, field))
        failed = [name for name, passed_check in (
            ("size",g["fit"]), ("estimate",g["estimated"]), ("screen95",g["screen"]),
            ("band",g["route"]), ("return95",g["enough"]), ("strict85",g["margin"]>0))
            if not passed_check]
        compare(actual["failures"], failed, ("refusal", key))
        reasons.update(failed)
        if not failed:
            passed[g["kind"]] += 1
        for treatment, values in M["breaks"](g).items():
            for field, value in values.items():
                compare(actual["break_even"][treatment][field], value, ("inverse", key, treatment, field))
    return model, dict(passed), dict(reasons)


def paths(rows, cases):
    table = {(r["id"],r["path"]):r for r in rows}
    need(len(rows) == len(table) == 528, "path identities")
    pairs, statuses = Counter(), Counter()
    for key, path, staged, single in M["paths"]():
        actual = table[key,path]
        cell = cases[key]
        for label, model in {"staged":staged,"single":single}.items():
            seen = actual[label]
            statuses[label+" "+model["status"]] += 1
            if model["status"] == "blocked":
                model.update(sold_micro=0, fees=0, rent=0, spend_delta=0, recovered_net=None,
                             realized=0, movements=[])
            for field in ("status","remaining","sold_micro","fees","rent","spend_delta","net","recovered_net"):
                compare(seen[field], model[field], ("arm", key, path, label, field))
            charged = cell["ticket"] if model["status"] != "blocked" else 0
            cash = 7667100 + model["sold_micro"] - charged
            native = 10000000 - model["fees"] - model["rent"]
            net = model["net"]
            more = {"sales":len(model["movements"]), "cash_micro":cash, "native":native,
                    "economic_net":net+model["rent"]*rate*scale if net is not None else None,
                    "below_eight":net < -280000*scale if net is not None else None}
            for field, value in more.items():
                compare(seen[field], value, ("arm", key, path, label, field))
            compare(Fraction(seen["realized_n"],seen["realized_d"]),
                    model["realized"]*scale, ("partial_basis",key,path,label))
            sales = [(e["step"],e["sold_raw"],e["proceeds_micro"]) for e in seen["events"]
                     if e["outcome"] == "fill"]
            compare(sales,model["movements"],("sale_sequence",key,path,label))
            for event in seen["events"]:
                price = M["PATHS"][path][event["step"]-1]
                compare(event["price"], price * 10000 if price else None, ("observation",key,path,label))
                if event["outcome"] != "fill":
                    compare(event["proceeds_micro"],None,("no_credit", key,path,label))
                    compare(event["sold_raw"],0,("no_credit", key,path,label))
                if "minimum_micro" in event:
                    amount = M["sell"](event["requested_raw"],event["price"],cell["kind"])
                    compare(event["minimum_micro"],amount,("quote",key,path,label))
        left, right = staged["net"], single["net"]
        compare(actual["difference"], left-right if left is not None and right is not None else None,
                ("pair_net",key,path))
        if left is not None and right is not None:
            pairs["staged_higher" if left > right else "single_higher" if right > left else "equal"] += 1
        if staged["status"] == "blocked":
            pairs["blocked"] += 1
        elif left is None or right is None:
            pairs["unresolved"] += 1
    return dict(statuses=sorted_counts(statuses), pairs=sorted_counts(pairs))


def controls(table):
    """Demonstrate specific mistakes that a balance-only check can miss."""
    case = "standard-165-620000-asset_then_bridge"
    records = {r["path"]:r for r in table if r["id"]==case}
    open_lot = records["absent_quote"]["staged"]
    need(open_lot["spend_delta"]>0 and open_lot["remaining"] == 153070 and open_lot["net"] is None,
         "partial proceeds could be mistaken for closure")
    gap = records["hard_gap"]["staged"]
    need(gap["net"] == -322034725500 and gap["below_eight"], "gap beyond 15 percent")
    failed = records["failed_sale"]["staged"]
    need(failed["fees"]==42000 and failed["rent"]==754475 and failed["remaining"]==612277
         and failed["net"] is None and failed["sold_micro"] == 0, "fee without sale")
    need(records["rally_gap"]["difference"]>0>records["rally_strong"]["difference"], "ranking flips")
    need(records["flat"]["single"]["net"]==-110407725500, "95 percent is not break-even")
    return {"case":case, "passed":["positive_spendable_open_lot","stop_gap","failed_fee_only",
                                  "ranking_reversal","flat_loss"]}


def sorted_counts(values):
    return dict(sorted(values.items()))


if __name__ == "__main__":
    sources = {}
    frozen = document("Frozen.json")
    public = M["LOCAL"]["source_receipts"]()
    for path, hash_value in public.items():
        compare(frozen["outputs/crypto_consensus/" + path], hash_value, ("source_pin", path))
    compare(frozen["work/pip-lab-v1/teams/exit_costs/Plan.md"],
            sha256((ROOT / "Plan.md").read_bytes()).hexdigest(), ("source_pin", "Plan.md"))
    cases, passed, reasons = grid(document("grid.json"))
    rows = document("paths.json")
    summary = paths(rows,cases)
    totals = document("summary.json")
    required = dict(passed=passed, blocked_reasons=reasons, synthetic_only=True, cases=48, paths=528,
                    higher=summary["pairs"]["staged_higher"], lower=summary["pairs"]["single_higher"],
                    equal=summary["pairs"]["equal"], paired=528-summary["pairs"]["blocked"]-summary["pairs"]["unresolved"])
    for name in ("single","staged"):
        required[name] = {k.split()[1]:v for k,v in summary["statuses"].items() if k.startswith(name)}
    compare(totals, required, ("summary",))
    report = dict(scope="Synthetic arithmetic only. Repeated configurations are dependent.",
                  input_sha256=sources, checks=sorted_counts(counts), controls=controls(rows), **summary)
    print(json.dumps(report, indent=2))
