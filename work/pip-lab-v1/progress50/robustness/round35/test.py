"""Reproduce the frozen study with Python 3.12 -B -I -S."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check
import marks


def synthetic():
    start = datetime(2026, 1, 1, 1)
    times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00Z") for h in range(25)]
    spec = dict(minimum=D(".01"), maximum=D(10), tick=D(".01"), step=D(".01"),
                quote_min=D(".1"), quote_max=D(10), min_funds=D(".1"))
    regular = (D(1), D(".90"), D(".95"))
    for hour in (0, 1, 4, 6, 12, 15, 24):
        for gap in (False, True):
            if hour == 0 and gap:
                continue
            op = D(".8") if gap else D(1)
            bars = dict.fromkeys(times, regular)
            bars[times[hour]] = (op, min(op, D(".8585")), op)
            price = D(".79") if gap else D(".99") if hour == 24 else D(".85")
            raw = op if gap or hour == 24 else D(".8585")
            credit = D(".5")*price*D(".999")
            trade = dict(buy="1.01", units=".5", debit=".505505", micro="0",
                         entry=times[0], exit=times[hour], reason="time" if hour == 24 else "stop",
                         execution="kucoin", decision="2026-01-01T00:00Z", symbol="X",
                         sell=str(price), credit=str(credit), net=str(credit-D(".505505")),
                         gross=str((raw-1)*D(".5")))
            observed = marks.inspect(trade, spec, bars)
            for h in marks.HOURS:
                stopped = hour < h
                assert observed[h]["exit"] == times[min(hour, h)]
                assert observed[h]["reason"] == ("stop" if stopped else "time")
                assert observed[h]["gap"] == str(int(gap and stopped))
                if h == hour:
                    assert D(observed[h]["raw_exit"]) == op
                if stopped:
                    assert observed[h]["credit"] == trade["credit"]
    for invalid in (None, (D("NaN"), D(1), D(1)), (D(1), D(2), D(1))):
        damaged = {**bars, times[8]: invalid}
        try:
            marks.inspect(trade, spec, damaged)
        except marks.Withheld as exc:
            assert exc.detail["outstanding_debit"] == ".505505" and exc.detail["hour"] == times[8]
        else:
            raise AssertionError("missing or malformed quote accepted")
    print("13 synthetic stop and timing checks, three withholding checks passed")


def worker_tests():
    for name in check.OWNERS:
        p = subprocess.run([sys.executable, "-B", "-I", "-S", "test.py"], cwd=HERE/name,
                           capture_output=True, text=True, errors="replace", timeout=120)
        if p.returncode:
            raise RuntimeError((name, p.stdout, p.stderr))
        print(name, "verified")


def review(summary):
    count = 0
    for line in (HERE/"Review.md").read_text(encoding="utf-8").splitlines():
        if not line.startswith(("| Full |", "| Restart |")):
            continue
        window, h, *cells = [s.strip().replace("−", "-") for s in line.split("|")[1:-1]]
        subset = [r for r in summary if r["window"] == window.lower() and r["hour"] == int(h)]
        assert len(subset) == 12 and len(cells) == 6
        for text, (group, field) in zip(cells, (("all", "gross"), ("all", "cost"), ("all", "net"),
                                              ("zec", "net"), ("other", "net"), ("all", "mean_pct"))):
            values = [D(r[field]) * (1 if field == "mean_pct" else 100) for r in subset if r["group"] == group]
            assert [D(x) for x in text.split(" to ")] == [round(f(values), 2) for f in (min,max)], line
            count += 2
    assert count == 96
    for p in HERE.rglob("*.md"):
        for dest in re.findall(r"\]\(([^)]+)\)", p.read_text(encoding="utf-8")):
            assert (p.parent / dest).is_file(), (p, dest)
    print("96 displayed values and all evidence links verified")


if __name__ == "__main__":
    marks.guard()
    synthetic()
    worker_tests()
    lots, summary, detail = check.archive()
    assert len(lots) == 3236 and len(summary) == 96 and not detail["new_observations"]
    for row in summary:
        if row["group"] == "other" or row["group"] == "all" and row["window"] == "restart":
            assert D(row["gross"]) < 0 and D(row["net"]) < 0
        if row["group"] != "zec":
            assert (D(row["net"]) > 0) == (D(row["no_best"]) > 0) == (D(row["no_worst"]) > 0)
    for key, report in detail["checks"]["breadth"].items():
        for hour, groups in report["marks"].items():
            for f in ("kucoin_net", "binance_net"):
                assert D(groups["other"][f]) < 0
                assert (D(groups["all"][f]) > 0) == (key.startswith("full|") and int(hour) >= 12)
    check.publish(lots, summary, detail)
    review(summary)
