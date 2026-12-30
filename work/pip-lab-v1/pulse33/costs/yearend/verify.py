"""Read-only pre-observation controls. Decimal enumeration checks Fraction sizing."""
from decimal import Decimal as D, localcontext
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent
PINS = {
    HERE.parents[1]/"operator"/"yearend"/"Plan.md":
        "13e81f93d012e8ea6827894bf32fae86a9b6c9c1a01d30b2de66c51a4a32ec89",
    HERE/"Plan.md": "a3915706a92f5c57ab8586025f27e2f5bb3acebc100e61b9f96eae8f33e78c55",
    HERE/"score.py": "a241acb5ac561e4b476244f9671c1cca8abc5ad493a37a14a17bb46cabd85895",
}


def verify():
    with localcontext() as ctx:
        ctx.prec = 110
        return _checks()


def _checks():
    if sys.version_info[:2] != (3, 12) or sys.flags.optimize or not all((
            sys.flags.utf8_mode, sys.flags.isolated, sys.flags.no_site, sys.dont_write_bytecode)):
        raise RuntimeError("run with Python 3.12 -X utf8 -B -I -S")
    for p, expected in PINS.items():
        assert sha256(p.read_bytes()).hexdigest() == expected, p
    mod = run_path(str(HERE / "score.py"))
    score, lock, finish = (mod[k] for k in ("score", "lock", "finish"))
    def rejects(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError(args)

    one = score("3991.017964", 2, "4000", 1)
    assert one["size"] == 1 and one["cases"]["20"]["opening_debit"] == "3999.999999928"
    none = score("3991.017965", 2, "4500", 2)
    assert none["status"] == "no_entry" and none["size"] == 0
    assert D("3991.017965") * D("1.002") + 1 == D("4000.00000093")
    assert all(r["ending_cash"] == r["idle_cash"] == "40000" and
               r["fees"] == r["opening_debit"] == r["cash_change"] == "0" and
               r["return_pct"] is r["net"] is None for r in none["cases"].values())
    assert score("3991.017965", 2, None, None) == none

    frozen = lock("CLASSA", "99.80", 40)
    assert frozen.size == 39 and D("99.80") * 40 * D("1.0005") + 1 < 4000
    rejects(finish, frozen, "CLASSB", "100", 100)
    rejects(finish, frozen, "classa", "100", 100)
    rejects(finish, frozen._replace(size=38), "CLASSA", "100", 38)
    rejects(finish, frozen, None, "100", 100)
    ok = finish(frozen, "CLASSA", "100", 39)
    assert ok["status"] == "closed" and {v["size"] for v in ok["cases"].values()} == {39}
    pending = finish(frozen, None, None, None)
    assert pending["reason"] == "missing_exit"
    assert score("99.80", 40, None, 100) == score("99.80", 40, "101", None) == pending
    short = finish(frozen, "CLASSA", "120", 38)
    assert short["reason"] == "insufficient_bid_units"
    for incomplete in (short, pending):
        assert incomplete["status"] == "unpriced" and incomplete["size"] == 39
        for b, path in incomplete["cases"].items():
            for field in ("entry_value", "entry_fee", "opening_debit", "idle_cash", "size"):
                assert path[field] == ok["cases"][b][field]
            for field in ("sale_value", "exit_fee", "gross", "fees", "net", "ending_cash",
                          "cash_change", "return_pct", "return_pct_ratio"):
                assert path[field] is None

    counter = score("100", 10, "100.25", 10)["cases"]
    assert counter["0"]["net"] == "2.5" and counter["0"]["fees"] == "0"
    assert counter["5"]["fees"] == "3.00125" and counter["5"]["net"] == "-0.50125"
    assert counter["5"]["opening_debit"] == "1001.5"
    assert counter["5"]["return_pct_ratio"] == [-401, 8012]
    assert counter["5"]["ending_cash"] == "39999.49875" and counter["20"]["net"] == "-3.505"
    split = score("100", 10, "100.5", 10)["cases"]
    assert split["5"]["net"] == "1.9975" and split["20"]["net"] == "-1.01"
    flat = score("100", 10, "100.00", 10)["cases"]
    assert [flat[b]["net"] for b in ("0", "5", "20")] == ["0", "-3", "-6"]
    penny = score("10", 1, "0.01", 1)["cases"]["20"]
    assert D(penny["ending_cash"]) < D(penny["idle_cash"])
    assert D(penny["net"]) == D("-12.01002")

    bad_prices = ("0", "0.000", " 3", "3 ", ".","-1", "1/5", "1e3", "NaN", "Inf", True, 3, 3.0)
    bad_sizes = (False, True, 0, -1, "4", 2.0)
    for bad in bad_prices:
        rejects(score, bad, 1, "1", 1)
        rejects(score, "1", 1, bad, 1)
    for bad in bad_sizes:
        rejects(score, "1", bad, "1", 1)
        rejects(score, "1", 1, "1", bad)
    rejects(score, None, 1, None, None)
    rejects(score, "1", None, None, None)

    checked = 0
    for ask in ("0.01", "0.12345678901234567890123", "35", "99.8", "100",
                "1995.508982", "1995.508983", "3991.017964", "3991.017965", "4100"):
        for units in (1, 2, 39, 40, 123):
            n = max(i for i in range(units + 1) if D(ask) * i * D("1.002") + 1 <= 4000)
            for bid in ("0.01", ask, "100.25", "4999.9999999"):
                result = score(ask, units, bid, units)
                assert result["size"] == n
                assert result["status"] == ("closed" if n else "no_entry")
                for code, rate in (("0", D(0)), ("5", D("0.0005")), ("20", D("0.002"))):
                    row = result["cases"][code]
                    fixed = int(n > 0 and code != "0")
                    debit = D(ask) * n * (1 + rate) + fixed
                    credit = D(bid) * n * (1 - rate) - fixed
                    gross = n * (D(bid) - D(ask))
                    net = credit - debit
                    assert D(row["opening_debit"]) == debit <= 4000
                    assert D(row["idle_cash"]) == 40000 - debit
                    assert D(row["fees"]) == gross - net
                    assert D(row["ending_cash"]) == 40000 + net
                    if n:
                        assert D(row["gross"]) == gross and D(row["net"]) == net
                        num, den = row["return_pct_ratio"]
                        assert num * debit == den * net * 100
                        assert D(row["return_pct"]) == round(net * 100 / debit, 12)
                    checked += 1
    assert checked == 600
    return dict(verified=True, synthetic=True, decimal_grid_cases=checked,
                quantity=frozen.size, short_bid_units=38, short_bid_status=short["status"],
                central_counterexample=counter["5"], study_observations=0, orders=0,
                qualifying_sales=0, scorer_sha256=PINS[HERE/"score.py"])


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
