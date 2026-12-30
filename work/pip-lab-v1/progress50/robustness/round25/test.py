"""Integrated anti-promotion checks and all nine local tests. No external services."""
from decimal import Decimal as D
from pathlib import Path
from subprocess import run
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stress
import weekly


def reject(call):
    try:
        call()
    except (ValueError, ArithmeticError, KeyError):
        return
    raise AssertionError("Malformed or untrusted sample was accepted")


def fixture():
    cases = {}
    for k in stress.MATCHED:
        row = dict(cash="8.5", no_best="8.2", no_asset="8.1", passive="8.3",
                   top="XRP", sales="100" if k[0] == "full" else "1",
                   missing="0", unresolved="0")
        cases[k] = (row, D("8.4"))
    return cases


def integration():
    # An artificial perfect historical pass must never count as new observations.
    details, flags = stress.decide(fixture())
    summary = stress.historical("invented", details, flags)
    assert summary["historical_pass"]
    assert not summary["live_authority"] and summary["actual_venue_expenses"] == "unknown"
    for k in ("verified_new_round_trips", "new_data_tests_passed", "independent_new_periods"):
        assert summary[k] == 0
    assert all(set(v) == {"cash", "daily", "passive"} for k, v in flags.items()
               if k.startswith("restart|"))
    k = ("full", "kucoin", "200")
    for field, value, failure in (("sales", "99", "sales"), ("no_asset", "8", "coin"),
                                  ("no_best", "8", "best"), ("passive", "8.5", "passive")):
        data = fixture()
        data[k][0][field] = value
        cases, tests = stress.decide(data)
        assert not tests["|".join(k)][failure] and not stress.historical("fixture", cases, tests)["historical_pass"]
    for field, value in (("missing", "1"), ("unresolved", "1"), ("no_best", "10"),
                         ("cash", "NaN"), ("passive", ""), ("sales", "-1")):
        data = fixture()
        data[k][0][field] = value
        reject(lambda: stress.decide(data))
    data = fixture()
    del data[k]
    reject(lambda: stress.decide(data))
    reject(lambda: stress.pinned(stress.ROOT / "source/Agreement.json", "f" * 64))
    reject(lambda: stress.decode(b"k,k\n1,2\n"))
    reject(lambda: stress.decode(b"a,b\n1\n"))
    reject(lambda: stress.decode(b"a,b\n1,2,3\n"))
    print("Integrated controls: synthetic success stays historical, four isolated failures,"
          " eleven malformed inputs rejected.")


def weekly_checks():
    pin = (HERE / "Weekly.sha256").read_text(encoding="ascii").strip()
    root = weekly.IDEAS
    agreement = json.loads(stress.pinned(root / "Agreement.json", pin))
    a, s, r = [stress.decode(stress.pinned(root / name, agreement["files"][name]))
               for name in ("Accounts.csv", "Sales.csv", "Reviews.csv")]
    _, _, tables = stress.source()
    for key, value in (("control", "7.00"), ("passive", "7.00"), ("unresolved", "1"),
                       ("missing", "1"), ("micro", "310"), ("extensions", "1")):
        altered = [dict(a[0], **{key: value}), *a[1:]]
        reject(lambda: weekly.prepare(tables, [altered, s, r]))
    reject(lambda: weekly.prepare(tables, [a[:-1], s, r]))
    reject(lambda: weekly.prepare(tables, [a, s[:-1], r]))
    reject(lambda: weekly.prepare(tables, [a, s, r[:-1]]))
    reject(lambda: weekly.prepare(tables, [a, s, [r[1], *r[1:]]]))
    reject(lambda: weekly.prepare(tables, [a, s, [dict(r[0], status="synthetic"), *r[1:]]]))
    reject(lambda: weekly.prepare(tables, [a, [dict(s[0], extended="1"), *s[1:]], r]))
    reject(lambda: weekly.check("0" * 64))
    print("Weekly controls: thirteen altered cases rejected.")
    for _, feed, micro in (k for k in stress.MATCHED if k[0] == "full"):
        full, restart = ({(x["decision"], x["symbol"]): D(x["net"]) for x in s
                          if (x["window"], x["feed"], x["micro"]) == (w, feed, micro)}
                         for w in stress.WINDOWS)
        shared = full.keys() & restart.keys()
        extra = ("2026-08-01T06:00Z", "BNB")
        assert len(shared) == 23 and all(full[k] == restart[k] for k in shared)
        assert restart.keys() - shared == {extra} and restart[extra] < 0
    print("Each weekly restart repeated 23 net amounts and added one losing BNB sale.")
    del tables, a, s, r
    stress.publish(*weekly.check(pin), False, "Weekly")


def specialists():
    for name in (*stress.OWNERS, "critic"):
        result = run([sys.executable, "-B", "-S", "test.py"], cwd=HERE / name,
                     capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        if result.returncode:
            raise RuntimeError((name, result.stdout, result.stderr))
        print(name, "verified")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__ and sys.dont_write_bytecode
    integration()
    specialists()
    stress.publish(*stress.check(), False)
    weekly_checks()
