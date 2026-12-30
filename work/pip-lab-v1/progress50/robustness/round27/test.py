"""Exercise the attribution, individual controls and sealed evidence offline."""
from decimal import Decimal as D
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare


def reject(fn):
    try:
        fn()
    except (ValueError, ArithmeticError):
        return
    raise AssertionError("malformed pairing accepted")


def synthetic():
    def row(t, net, **kwargs):
        item = dict(window="full", signal="kucoin", execution="kucoin", mode="daily", micro="0",
                    decision=t, symbol="BTC", entry="t1", exit="t2", units="1", reason="time",
                    net=str(net))
        item.update(kwargs)
        return item

    a = {"a": row("a", "0.2"), "b": row("b", "-0.1"), "c": row("c", "-0.5")}
    b = {"a": row("a", "0"), "b": row("b", "0.2", units="2"), "d": row("d", "0.1")}
    out = compare.diagnostic(a, b)
    assert out["strict"] == 1 and out["paired"] == 2
    assert D(out["floor"]) == D("-.1") and D(out["lower_complete_net"]) == D("-.4")
    assert out["paired_floor_above_weaker_account"]
    assert D(out["price_delta"]) == D("-.2") and D(out["changed_delta"]) == D(".3")
    assert D(out["unilateral_delta"]) == D(".6") and D(out["total_delta"]) == D(".7")
    assert D(out["binance_sole_gain"]) == D(out["kucoin_sole_gain"]) == D(".2")
    reverse = compare.diagnostic(b, a)
    for k in ("price_delta", "changed_delta", "unilateral_delta", "total_delta"):
        assert D(reverse[k]) == -D(out[k])
    assert D(reverse["floor"]) == D(out["floor"])
    reject(lambda: compare.diagnostic({}, b))
    for name, value in (("symbol", "ETH"), ("decision", "wrong"), ("entry", "t0"),
                        ("net", "NaN")):
        changed = dict(a, a=dict(a["a"], **{name: value}))
        reject(lambda: compare.diagnostic(changed, b))
    reject(lambda: compare.diagnostic(dict(a, c=row("c", "Infinity")), b))
    reject(lambda: compare.index([a["a"], a["a"]]))
    reject(lambda: compare.index([dict(a["a"], execution="unlisted")]))
    print("Attribution, reversals, singleton exclusion, symmetry and eight rejection tests passed.")


def workers():
    for owner in compare.OWNERS:
        options = ["--ledger"] if owner in ("median_day", "concentration") else []
        p = subprocess.run([sys.executable, "-B", "-S", "test.py", *options],
                           capture_output=True, text=True, errors="replace", cwd=HERE / owner,
                           timeout=120)
        if p.returncode:
            raise RuntimeError((owner, p.stdout, p.stderr))
        print(owner, "verified")


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    synthetic()
    workers()
    rows, result = compare.check()
    assert result["findings"]["paired_floor_above_weaker_account"] == 5
    assert all(D(r["floor"]) <= min(D(r["kucoin_net"]), D(r["binance_net"])) for r in rows)
    assert sum(row["paired"] for row in rows) == 1574
    assert sum(row["strict"] for row in rows) == 1464
    assert sum(row["one_sided"] for row in rows) == 20
    assert sum(event["strict"] for case in result["cases"].values()
               for event in case["reversals"]) == 1
    compare.publish(rows, result)
