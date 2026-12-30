"""Cross-check the established loader, original decimal prices and handoff links."""
from decimal import Decimal
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import archives as a


def check_loader():
    source = a.LAB / "teams/net_hold"
    sealed = json.loads(a.verified(source / "Seal.json",
        "12c961a1f75ea35e011b6db10f0de4ee0f67e361954c0ef1f912961dd55d5133"))
    for key in ("record.py", "data.py"):
        a.verified(source / key, sealed["method"]["codes"][key])
    sys.path.insert(0, str(source))
    import data
    tape, totals = data.load()
    assert totals["missing_bars"] == 0
    count = 0
    for ticker in a.SYMBOLS:
        for timestamp, *ohlc in a.binance(ticker):
            row = tape.bar(ticker + "USDT", timestamp // a.H)
            assert [Decimal(str(x)) for x in row[:4]] == ohlc
            count += 1
    assert count == totals["total_bars"] == 148344
    print(count, "Binance rows and", count * 4, "exact prices matched the reference loader")


def check_docs():
    owners = "retest residual steady expansion recovery dip breadth downside critic".split()
    notes = [HERE.parent / name / "round2/Note.md" for name in owners]
    notes.extend([HERE / "Assignments.md", HERE / "Review.md"])
    n = 0
    for path in notes:
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            assert (path.parent / target).exists(), (path, target)
            n += 1
    print(len(notes), "documents and", n, "local links verified")


if __name__ == "__main__":
    report = a.audit()
    assert report == json.loads((HERE / "Coverage.json").read_bytes())
    counts = {k: sum(row[k] for row in report["coverage"].values())
              for k in report["coverage"]["BNB"]}
    assert counts == dict(earlier=65352, paired=82992, different_close=78366,
                          kucoin_tail=4536, binance_exact_decimal_roundtrip=593376)
    print(counts)
    check_loader()
    check_docs()
