"""Revalue the frozen mark basket from a recorded Dec 31 file. No collection or writes."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
MODEL="f2b1feff48f644318496ef430d98085df1545f1479f4027c70dd7787b94c066c"
FROZEN="32ec8bb41c69870cc82d30590b5dae13d15abe17027e1388f77a31954800ba5b"


def _require(ok):
    if not ok:
        raise ValueError("Unverified basket or observation")


def _load():
    file=HERE/"simulate.py"
    _require(file.resolve()==file and sha256(file.read_bytes()).hexdigest()==MODEL)
    return runpy.run_path(str(file))


def _combine(m, template, base, target, pairer):
    """Account for each original member once. Do not re-rank or replace names."""
    frozen=m["select"](base)
    _require(template["eligible"]==frozen["eligible"])
    _require(template["reference_symbols_sha256"]==frozen["reference_symbols_sha256"])
    _require(len(template["picks"])==len(frozen["picks"])==10)
    for a,b in zip(template["picks"],frozen["picks"],strict=True):
        _require(all(a.get(k)==v for k,v in b.items()))
    paired=pairer(base,target)
    _require(paired["status"]=="matched" and not paired["verified_pairs"] and not paired["returns"])
    _require(paired["dates"]==[m["START"],m["END"]] and not paired["investment_eligible"])
    allowed=set(paired["candidates"])
    lookup={r["symbol"]:r for r in target}
    _require(len(lookup)==len(target))
    report=deepcopy(template)
    ratios, held, reasons={},{},Counter()
    for _,row in m["universe"](base)[0]:
        key=row["symbol"]
        item=lookup.get(key)
        reason=None
        if item is None:
            reason="missing_security"
        elif item["name"]!=row["name"]:
            reason="name_changed"
        elif item["kind"]!="common":
            reason="class_changed"
        elif item["currency"]!="TWD":
            reason="unsupported_currency"
        elif item["price_kind"]!="close" or not m["amount"](item["price"]):
            reason="missing_or_invalid_close"
        elif type(item.get("volume")) is not int or not 0<item["volume"]<10**18:
            reason="missing_or_zero_volume"
        elif key not in allowed:
            reason="unverified_mark"
        if reason is not None:
            reasons[reason]+=1
            held[key]=reason
            ratios[key]=None
        else:
            ratios[key]=Fraction(item["price"])/Fraction(row["price"])
    for pick in report["picks"]:
        key=pick["symbol"]
        ratio=ratios[key]
        pick.update(target_price=lookup[key]["price"] if ratio is not None else None,
                    mark_change_pct=m["pct"](ratio),reason=held.get(key))
    marks=m["compare"]([ratios[x["symbol"]] for x in report["picks"]],list(ratios.values()))
    _require(marks["reference"]["missing"]==sum(reasons.values()))
    if not marks["reference"]["missing"]:
        status="complete_marks"
    elif marks["reference"]["observed"]:
        status="partial_marks"
    else:
        status="withheld"
    report.update(status=status,status_reason="unadjusted_diagnostic_only",
                  reference_missing=dict(sorted(reasons.items())),
                  missing_symbols=dict(sorted(held.items())),comparison=marks,
                  spread_cash_pp=marks["basket"]["mean_pct"],selected_names_replaced=0)
    return report


def price(slot):
    m=_load()
    frozen=m["simulate"]()
    saved=HERE/"Result.json"
    _require(m["file_hash"](saved)==FROZEN and m["encoded"](frozen)==saved.read_bytes())
    _require(type(slot) is str and slot in ("early","late"))
    state,_,base=m["evidence"]()
    if not (HERE.parent/slot).exists():
        return dict(frozen,slot=slot,status_reason="no_saved_attempt")
    proof=state["replay"](slot)
    if proof["status"]!="target_day" or proof["asof"]!=m["END"]:
        return dict(frozen,slot=slot,status="withheld",status_reason="no_verified_target_day")
    req,raw,target=state["evidence"](slot)
    _require(sha256(raw).hexdigest()==proof["raw_sha256"])
    _require(state["assessment"](slot,req,raw)["status"]=="target_day")
    _require(proof["pairing"]==state["PAIR"](base,target))
    report=_combine(m,frozen,base,target,state["PAIR"])
    return dict(report,slot=slot,target_received_utc=req["retrieved_utc"],
                target_sha256=proof["raw_sha256"],selection_sha256=FROZEN)


def main():
    if not (sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Use Python 3.12 -B -I -S")
    if len(sys.argv)!=2 or sys.argv[1] not in ("early","late"):
        raise SystemExit("Expected early or late")
    try:
        report=price(sys.argv[1])
        print(_load()["encoded"](report).decode("ascii"),end="")
        return 0 if report["status"] in ("complete_marks","partial_marks") else 1
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        print('{"status":"unverified_inputs","orders":0,"research_only":true,"investable_return":null}')
        return 1


if __name__=="__main__":
    raise SystemExit(main())
