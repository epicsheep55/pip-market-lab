import csv
import hashlib
import json
import sys
from decimal import Decimal as D
from pathlib import Path
from module import analyze, audit, GROUPS, CHARGES


def trade(d, m, units, price, stop=False):
    q, sell, extra = D(units), D(price), D(m) / 1000000
    debit = q + q / 1000 + extra
    credit = q * sell - q * sell / 1000 - extra
    return dict(decision=d, symbol="X", units=units, buy="1", sell=price,
                entry="open", exit="early" if stop else "tomorrow",
                reason="stop" if stop else "time", debit=str(debit),
                credit=str(credit), net=str(credit - debit), gross=str(q * (sell - D(".997"))))


def invented():
    rows = {}
    for g in GROUPS:
        for m in CHARGES:
            rows[g + (m,)] = [
                trade("same", m, ".42", "1.001"),
                trade("size", m, ".6193" if m == "0" else ".6191", "1.04"),
                trade("exit", m, ".5", "1.04" if m == "0" else ".84", m != "0"),
                trade("only_" + m, m, ".5", ".92" if m == "0" else "1.05"),
            ]
    return rows


def synthetic():
    output = json.loads(json.dumps(analyze(invented())))
    assert len(output) == 8
    for name, data in output.items():
        assert (data["checked"], data["unchanged"], data["changed"], data["only_here"]) == (4, 1, 2, 1)
        assert data["erased"] == 1 and data["net_positive"] == 2
        if name.endswith("|200"):
            change = data["delta_200_minus_0"]
            assert D(change["unchanged"]) == D("-.0004")
            assert D(change["changed"]) == D("-.100707592")
            assert D(change["only_here"]) == D(".064535")
            assert D(data["extra_both_sides"]) == D(".0016")
    key = GROUPS[0] + ("200",)
    for fault in ("cell", "duplicate", "principal", "cap", "debit", "credit",
                  "net", "gross", "symbol", "nonfinite", "wrong charge", "no exit"):
        rows = invented()
        book = rows[key]
        if fault == "cell":
            del rows[key]
        elif fault == "duplicate":
            book.append(book[0])
        elif fault == "principal":
            book[0] = trade("same", "200", ".4199", "1.001")
        elif fault == "cap":
            book[0] = trade("same", "200", ".6193", "1.001")
        elif fault == "nonfinite":
            book[0]["credit"] = "NaN"
        elif fault == "wrong charge":
            book[0] = trade("same", "0", ".42", "1.001")
        elif fault == "no exit":
            book[0]["exit"] = ""
        else:
            book[0][fault] = "0"
        try:
            analyze(rows)
        except ValueError:
            continue
        raise AssertionError(fault)
    boundary = dict(trade("exact", "0", ".5", ".999"), buy="1.001", gross="0",
                    debit=".5010005", credit=".4990005", net="-.002")
    _, out = audit(GROUPS[0] + ("0",), [boundary])
    assert D(out["adverse_and_rounding"]) == D(".001")
    assert D(out["gross_less_net"]) == D(".002")
    try:
        audit(GROUPS[0] + ("0",), [dict(boundary, gross="-.000000000001")])
    except ValueError:
        pass
    else:
        raise AssertionError("Understated adverse pricing escaped")
    print("15 synthetic scenarios passed")


if __name__ == "__main__":
    synthetic()
    if "--ledger" in sys.argv:
        eligible = {g + (m,): [] for g in GROUPS for m in CHARGES}
        path = Path(__file__).resolve().parents[1] / "Opportunities.csv"
        with path.open("rb") as raw:
            assert hashlib.file_digest(raw, "sha256").hexdigest() == "058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e"
        with path.open(encoding="utf-8", newline="") as source:
            for r in csv.DictReader(source):
                if r["status"] == "ok":
                    eligible["full", r["feed"], r["micro"]].append(r)
                    if r["decision"] >= "2026-08-01T00:00Z":
                        eligible["restart", r["feed"], r["micro"]].append(r)
        result = analyze(eligible)
        assert sum(len(v) for k, v in eligible.items() if k[0] == "full") == 1901
        for k, rows in eligible.items():
            summary = result["|".join(k)]
            assert len(rows) == summary["checked"] > 0
            assert sum(D(r["credit"]) > D(r["debit"]) for r in rows) == summary["net_positive"]
            assert sum(D(r["gross"]) + D(r["debit"]) - D(r["credit"]) for r in rows) == D(summary["gross_less_net"])
        print(json.dumps(result, indent=2))
