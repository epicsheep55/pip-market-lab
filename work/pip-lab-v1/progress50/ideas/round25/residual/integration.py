"""Python 3.12 -B -I -S. In-memory venue only. No archive or report imports."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import Mock
import json
import sys

here = Path(__file__).resolve().parents[1] / "retest"
root = here.parents[2]
freeze = json.loads((here / "Freeze.json").read_bytes())
for file in (here / "primary.py", here / "rolling.py", root / "continuation/day.py"):
    assert sha256(file.read_bytes()).hexdigest() == freeze[file.relative_to(root).as_posix()]
sys.path.insert(0, str(here))
import primary

H, price = 3600, D(".50")
ticket = NS(units=D("1.2"), price=price, principal=D(".60"), debit=D(".6006"))
rule = NS(step=D(".1"), tick=D(".01"))
venue = NS(H=H, iso=str, epoch=int, terms=lambda cash: D(".62"), STOP=D(".85"),
           FEE=D(".001"), FLOOR=D(".42"), Decline=object, bounds=lambda *args: False,
           ticked=lambda level, *args: level)
stub = ModuleType("fixed")
stub.__dict__.update(v=venue, D=D, TICKET=D(".62"), DAY=24*H, H=H,
                     integrity=lambda *args: None, module={"fit": lambda *args: ticket})
sys.modules["fixed"] = stub
sys.path.insert(0, str(root / "continuation"))
import day

day.U, day.TIMES = 72*H, {"test": 0}
day.SOLD = "entry exit reason units buy sell debit credit net gross".split()
symbols = "A B B B B A B A A A A A".split()
picks = {i*6*H: {"toy": name} for i, name in enumerate(symbols)}
market = {s: {h*H: NS(c=price, o=price) for h in range(-1, 73)} for s in "AB"}
quote = day.initial


def exercise(kind, sell, missing):
    venue.sale = lambda book, symbol, entry, end, *args: (end, kind, price, sell, missing)
    day.initial = Mock(wraps=quote)
    row, sales, reviews, issue = primary.replay(
        day, ("test", "toy", 0), picks, {"cash": "8"}, {"A": rule, "B": rule},
        D(8), {}, market=market)
    calls = [(int(c.args[2][2]) // H, c.args[2][3]) for c in day.initial.call_args_list]
    states = [r["status"] for r in reviews]
    if sell is None or missing:
        assert calls == [(0, "A")] and states == ["unresolved"] and sales == []
        assert issue["cause"] == ("first_day_mark" if missing else kind)
        assert row["unresolved"] == row["missing"] == 1 and row["sales"] == 0
        assert row["outstanding_debit"] == issue["debit"] == D(".6006")
        assert row["remaining_cash"] == D("7.3994")
        assert all(row[key] == "" for key in ("cash", "no_best", "no_asset", "no_zec"))
        print(issue["cause"], "1 quote, stopped with 0.6006 outstanding and 7.3994 remaining")
    else:
        assert not issue and len(sales) == 2 and row["cash"] == D("7.9976")
        assert states == ["bought"] + ["busy"]*4 + ["budget", "bought"] + ["busy"]*4 + ["late"]
        assert calls == [(0, "A"), (36, "B")] and row["budget"] == 1
        print("A rejected at hour 30 before quote, only quotes", calls)


exercise("missing_sale", None, False)
exercise("time", price, True)
exercise("time", price, False)
