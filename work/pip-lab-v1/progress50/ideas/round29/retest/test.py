"""Synthetic feed separation and price coverage controls only."""
from pathlib import Path
from types import SimpleNamespace
from decimal import Decimal as D
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from primary import checked_code, schedules, merge_checked, Verified, guard

sys.addaudithook(guard)
daily = checked_code()
H = 3600
clock = list(range(0,48*H,6*H))
names = ["A","B"]
raw = [dict(decision=str(t), kucoin="A", binance="B") for t in clock]
filtered = [dict(decision=str(t), kucoin=("A" if t != 6*H else ""),
                 binance=("B" if t in (6*H,42*H) else "")) for t in clock]


def choices(vals):
    return schedules((clock, map(str,clock)), vals, raw, names)


picks = choices(filtered)
assert picks["kucoin"][0]=="A" and picks["binance"][0]==""
assert picks["kucoin"][6*H]=="" and picks["binance"][6*H]=="B"
for malformed in ([dict(filtered[0],kucoin="B"),*filtered[1:]], filtered[:-1],
                  [filtered[1],filtered[0],*filtered[2:]]):
    try:
        choices(malformed)
    except (AssertionError,ValueError):
        continue
    raise AssertionError("invalid schedule admitted")


class Absent(Exception):
    def __init__(self,t,why):
        self.t, self.what, self.debit = t, why, D(0)


c = SimpleNamespace(v=SimpleNamespace(terms=lambda cash:min(D(".62"),cash/10),iso=str,epoch=int),
                    TICKET=D(".62"), TIMES={"full":0}, U=48*H,H=H,Absent=Absent,
                    SOLD="entry exit reason units buy sell debit credit net gross".split())
first = ("kucoin",0,"0","A")
second = ("binance",0,str(6*H),"B")
record = (str(H),str(25*H),"time",D(".5"),D("1"),D("1.2"),D(".5005"),D(".5994"),D(".0989"),D(".1"))
cache = {first:("ok",record,"daily")}
assert merge_checked(cache,{first:cache[first],second:("close",None,"old")})==1
assert cache[second]==("close",None,"round27")
try:
    merge_checked(cache,{second:("open",None,"old")})
except AssertionError:
    pass
else:
    raise AssertionError("inconsistent refusals not rejected")
verified = Verified(c,SimpleNamespace(cache=cache),{first:"daily",second:"round27"})
for f in ("kucoin","binance"):
    acct,reviews,trades,issue = daily["replay"](c,("full",f,0),picks[f],(8,8),verified,None)
    assert not issue and len(reviews)==8
    if f=="kucoin":
        assert acct["sales"]==1 and acct["cash"]==D("8.0989")
        assert [r["status"] for r in reviews]==["bought","blank","busy","busy","busy","late","late","late"]
    else:
        assert acct["sales"]==0 and acct["cash"]==D(8) and acct["refused_close"]==1
        assert reviews[-1]["status"]=="late"
assert not verified.flags
for cash, fee, reason in ((D(6),0,"lower_cap"),(D(8),200,"absent_price")):
    try:
        verified.lookup(dict(feed="kucoin",micro=fee,decision="0",symbol="A"),cash,None)
    except Absent as err:
        assert err.what==reason
    else:
        raise AssertionError("substituted a mismatched quote")
assert len(verified.flags)==2
print("PASS: distinct feeds, schedule checks, refusals, timing, lower cap and missing prices")
