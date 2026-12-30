"""Synthetic checks only. No historical loader is imported."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from primary import Days, observe, summary
from daycache import cache_key, provenance

h = 3600
assert observe(0, "", 0, h) == "blank"
assert observe(0, "ABC", 0, h) == "busy"
assert observe(0, "ABC", -1, 25*h) == "late"
assert observe(0, "ABC", -1, 26*h) == "quote"
spent = summary({}, [], Counter(), {"debit": D(".55"), "cause":"gap"}, (D(8),D(7)))
assert spent["remaining_cash"] == D("7.45") and spent["unresolved"] == 1 and spent["cash"] == ""
mock = SimpleNamespace(TICKET=D(".62"), v=SimpleNamespace(terms=lambda x:min(x/10,D(".62"))))
mock.SOLD = "entry exit reason units buy sell debit credit net gross".split()
memo = Days(mock, {"ABC":None})
lot = ("feed", 200, "date", "ABC")
key = cache_key(mock,lot,D(".62"))
assert key == lot and cache_key(mock,lot,D(".61")) != key
memo.add(key, "open", None, "archive")
memo.add(key, "open", None, "daily")
assert memo.cache[key] == ("open", None, "daily")
assert provenance(("full","a","b","daily",200),"source") == "crossed"
info = dict(window="full", feed=lot[0], micro=lot[1], decision=lot[2], symbol=lot[3])
assert memo.lookup(info,D(8),None)==("open",None,"daily")
calls = []
def new_price(market, rule, lot, cash, cache):
    calls.append(lot)
    cache[cache_key(mock,lot,mock.v.terms(cash))] = ("close",None,"shared_day")
    return "close",None,"computed"
mock.initial = new_price
assert memo.lookup(info,D(6),None) == ("close",None,"computed")
assert memo.lookup(dict(info,window="restart"),D(6),None) == ("close",None,"shared_day")
assert len(calls) == len(memo.new) == 1
assert memo.lookup(dict(info,feed="other"),D(6),None)[2] == "computed"
assert memo.lookup(dict(info,micro=0),D(6),None)[2] == "computed"
assert len(calls) == len(memo.new) == 3
print("PASS: review order, withholding, reuse by exact cap, venue, charge and clock")
