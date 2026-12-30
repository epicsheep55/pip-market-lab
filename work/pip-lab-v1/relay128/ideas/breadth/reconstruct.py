"""PIP-440. Rebuild the review calendar from released ranks, without market input."""
from collections import Counter
import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
SOURCE = "progress50/ideas/round47/"
PLAN = "relay128/ideas/Plan.md"
PINS = {
    PLAN: "2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6",
    SOURCE+"Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    SOURCE+"breadth/Receipt.json": "5d30995629899edda5d763b1c67a8b73bf2a8b54fb1b6f1a4d7393d311dff68e",
    SOURCE+"breadth/Choices.csv": "a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7",
    SOURCE+"breadth/Ranks.csv": "4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355",
}
SYMS = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
FEEDS = ("kucoin","binance")
START, RESET, END = (datetime(y,m,1,tzinfo=UTC) for y,m in ((2025,8),(2026,8),(2026,12)))
H = timedelta(hours=1)


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def checked(name):
    path = LAB / name
    assert path.resolve() == path and path.is_relative_to(LAB)
    data = path.read_bytes()
    assert sha256(data).hexdigest() == PINS[name], name
    return data


def duration(symbol, rising):
    if symbol not in ("", *SYMS) or type(rising) is not int or not 0 <= rising <= 7:
        raise ValueError("Invalid released rank")
    if not symbol:
        return ""
    if rising < 4:
        raise ValueError("Nomination without required breadth")
    return 72 if rising == 7 else 24


def in_time(d, hours):
    assert hours in (24, 72)
    return d + (1 + hours) * H < END


def tests():
    for rising in range(8):
        assert duration("", rising) == ""
    for sym in SYMS:
        assert [duration(sym, i) for i in range(4, 8)] == [24, 24, 24, 72]
    for hours in (24, 72):
        assert not in_time(END-(hours+1)*H, hours)
        assert in_time(END-(hours+2)*H, hours)
        assert not in_time(END-hours*H, hours)


def summarize(window):
    named = [(d,s,n) for d,s,_,n in window if s]
    out = dict(dates=len(window), blank=len(window)-len(named), nonblank=len(named))
    for n in (24,72):
        group = [(d,s) for d,s,k in named if k == n]
        ready = sum(in_time(d, n) for d,_ in group)
        out[str(n)] = dict(named=len(group), eligible=ready, late=len(group)-ready)
    out["eligible"] = sum(out[k]["eligible"] for k in ("24","72"))
    out["late_nonblank"] = len(named)-out["eligible"]
    out["rising_named"] = dict(sorted(Counter(str(x) for _,s,x,_ in window if s).items()))
    assert out["nonblank"] == sum(out[k]["named"] for k in ("24","72"))
    assert out["72"]["named"] == out["rising_named"].get("7",0)
    return out


def derive():
    assert sys.version_info[:2] == (3,12) and __debug__
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    tests()
    checked(PLAN)
    checked(SOURCE+"Release.json")  # Content hash only.
    parent = json.loads(checked(SOURCE+"breadth/Receipt.json"))
    assert parent["duplicates"] == parent["missing"] == 0
    assert parent["files"] == {f:PINS[SOURCE+"breadth/"+f] for f in ("Ranks.csv","Choices.csv")}
    choices, ranks = [csv.reader(StringIO(checked(SOURCE+"breadth/"+name).decode("ascii")))
                      for name in ("Choices.csv","Ranks.csv")]
    assert next(choices) == ["decision", *FEEDS]
    assert next(ranks) == ["feed","decision","rising","down_hours",*SYMS,"maximum","ties","winner"]
    dates = [START+i*6*H for i in range(1948)]
    assert dates[-1]+6*H == END and dates[-488] == RESET and len(set(dates)) == len(dates)
    picks = {}
    for d, (when,k,b) in zip(dates,choices,strict=True):
        assert when == stamp(d)
        picks[d] = (k,b)
    text = StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["feed","decision","symbol","rising","hours"])
    counts = {}
    for idx, feed in enumerate(FEEDS):
        rows = []
        for d in dates:
            f, when, growth, weak, *tail = next(ranks)
            assert f == feed and when == stamp(d) and len(tail) == 10
            rising, down = int(growth), int(weak)
            points = list(map(int,tail[:7]))
            assert 0 <= down <= 24 and all(0 <= x <= down for x in points)
            maximum = max(points)
            ties = points.count(maximum)
            assert [str(maximum),str(ties)] == tail[7:9]
            valid = rising >= 4 and maximum > 0 and ties == 1
            expected = SYMS[points.index(maximum)] if valid else ""
            symbol = picks[d][idx]
            assert expected == symbol == tail[-1]
            hours = duration(symbol, rising)
            writer.writerow([feed,when,symbol,rising,hours])
            rows.append((d,symbol,rising,hours))
        for label, window in (("full", rows), ("restart", rows[-488:])):
            key = feed+"|"+label
            counts[key] = summarize(window)
            assert counts[key]["nonblank"] == parent["counts"][key]["reasons"]["chosen"]
    assert next(ranks,None) is None
    cutoffs = {}
    for n in (24,72):
        last = max(d for d in dates if in_time(d,n))
        assert END-last == (n+6)*H and not in_time(last+6*H,n)
        cutoffs[str(n)] = dict(last_eligible_review=stamp(last), first_ineligible_review=stamp(last+6*H))
    data = text.getvalue().encode("ascii")
    receipt = dict(inputs=PINS, plan=PINS[PLAN], program=sha256(Path(__file__).read_bytes()).hexdigest(),
                   files={"Schedule.csv":sha256(data).hexdigest()}, rows=len(dates)*2, counts=counts,
                   choice_rows=len(dates), rank_rows=len(dates)*2, missing=0, duplicates=0,
                   ranking_disagreements=0, cutoffs=cutoffs, exclusive_end=stamp(END))
    return data,receipt


def encode(receipt):
    return (json.dumps(receipt, sort_keys=True, indent=2)+"\n").encode("ascii")


def main():
    data, receipt = derive()
    assert (HERE/"Schedule.csv").read_bytes() == data
    assert (HERE/"Receipt.json").read_bytes() == encode(receipt)
    return receipt


if __name__ == "__main__":
    print(encode(main()).decode("ascii"),end="")
