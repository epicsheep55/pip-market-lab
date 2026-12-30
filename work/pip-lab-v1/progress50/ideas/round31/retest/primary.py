"""PIP-343. Settle the approved schedules against immutable daily appointments."""
from collections import Counter
import csv
from datetime import UTC, datetime
from decimal import Decimal as D, getcontext
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path
import sys

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
        and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Use Python 3.12 -B -I -S")
getcontext().prec = 50
HOME = Path(__file__).resolve().parent
TEAM = HOME.parent
ROOT = HOME.parents[2]
PLAN = TEAM / "Plan.md"
CONTROLS = ROOT / "source/Accounts.csv"
PRICES = ROOT / "robustness/round29/Prices.json"
LOTS = PRICES.with_name("Opportunities.csv")
PINS = {
    PLAN: "2e94042079d88e30b465b362bd9241fdaf4f9f91bff15e10e6bc14633bfa1c4e",
    CONTROLS: "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    LOTS: "058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
    PRICES: "9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42",
}
NAMES = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
FEEDS = ("kucoin","binance")
FEES = (0,200)
H = 3600
CAP = D(".62")
MONEY = "units buy sell debit credit net gross".split()
LOT_FIELDS = ["entry","exit","reason",*MONEY]
IDENTITY = "window feed micro decision symbol".split()
HEAD = IDENTITY + LOT_FIELDS + ["settled","cap"]


def stamp(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def epoch(s):
    t = int(datetime.fromisoformat(s).timestamp())
    assert stamp(t) == s and t % H == 0
    return t


START = {"full":epoch("2025-08-01T00:00Z"), "restart":epoch("2026-08-01T00:00Z")}
END = epoch("2026-12-01T00:00Z")
CASES = list(product(START, FEEDS, FEES))


def hashed(path):
    assert path == path.resolve() and path.is_relative_to(ROOT)
    return sha256(path.read_bytes()).hexdigest()


def frozen(schedule, choice_pin, parent_pin):
    assert schedule.is_relative_to(TEAM) and schedule.name == "Choices.csv"
    pins = {**PINS, schedule:choice_pin}
    if parent_pin:
        pins[TEAM / "Freeze.json"] = parent_pin
    for file, expected in pins.items():
        assert hashed(file) == expected, file.name
    return {file.relative_to(ROOT).as_posix():hashed(file)
            for file in (*pins, HOME / "primary.py", HOME / "test.py")}


def read(path):
    with path.open("r", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def load_schedule(path):
    decisions = {}
    records = read(path)
    for window, begin in START.items():
        decisions[window] = []
        for d in range(begin, END, 6*H):
            r = next(records)
            assert r["window"] == window and r["decision"] == stamp(d)
            assert all(r[feed] in ("",*NAMES) for feed in FEEDS)
            decisions[window].append((d,r))
    assert next(records,None) is None
    assert [len(x) for x in decisions.values()] == [1948,488]
    return decisions


def controls():
    base = {}
    for r in read(CONTROLS):
        if r["mode"] != "daily" or r["execution"] != r["signal"]:
            continue
        key = r["window"],r["execution"],int(r["micro"])
        assert key not in base and not int(r["missing"]) and not int(r["unresolved"])
        base[key] = D(r["cash"]),D(r["passive"])
    assert set(base) == set(CASES)
    return base


def validate(r, d, micro):
    assert r["status"] in ("close","open","ok") and r["origin"]
    if r["status"] != "ok":
        assert not any(r[k] for k in LOT_FIELDS)
        return
    e, j = epoch(r["entry"]),epoch(r["exit"])
    assert e == d+H <= j <= d+25*H
    assert r["reason"] == ("time" if j == d+25*H else "stop")
    q,buy,sell,debit,credit,net,gross = (D(r[f]) for f in MONEY)
    extra = D(micro)/1_000_000
    assert min(q,buy,sell)>0 and D(".42") <= q*buy < debit <= CAP
    assert debit == q*buy*D("1.001")+extra
    assert credit == q*sell*D(".999")-extra
    assert net == credit-debit <= gross


def appointments():
    evidence = json.loads(PRICES.read_bytes())
    assert evidence["table"] == PINS[LOTS] and D(evidence["cap"]) == CAP
    assert not evidence["missing"] and not evidence["unresolved"]
    quotes = {}
    for r in read(LOTS):
        f,m,d,s = r["feed"],int(r["micro"]),epoch(r["decision"]),r["symbol"]
        assert f in FEEDS and m in FEES and s in NAMES
        assert START["full"] <= d and d % (6*H) == 0 and d+25*H < END
        key = f,m,d,s
        assert key not in quotes
        validate(r,d,m)
        quotes[key] = r
    assert len(quotes)==evidence["size"]==3560
    assert Counter(v["status"] for v in quotes.values())==evidence["statuses"]
    assert Counter(v["origin"] for v in quotes.values())==evidence["origin"]
    return quotes


def funded(key, calendar, control, quotes, end=END):
    """No unobserved proceeds are spendable until the sale hour has passed."""
    window, feed, micro = key
    base = dict(window=window, feed=feed, micro=micro)
    cash = peak = D(8)
    draw = gross = best = D(0)
    sold, reviewed = [], []
    states, earnings = Counter(), Counter()
    pending = None
    problem = {}
    for d, row in [*calendar,(end,None)]:
        if pending is not None and epoch(pending["exit"]) < d:
            cash += pending["credit"]
            pending["settled"] = cash
            pending["cap"] = CAP
            assert cash >= 0
            gross += pending["gross"]
            best = max(best, pending["net"])
            earnings[pending["symbol"]] += pending["net"]
            peak = max(peak,cash)
            draw = max(draw,peak-cash)
            sold.append(pending)
            pending = None
        if d == end:
            if pending is not None:
                problem = dict(**base, decision=pending["decision"], symbol=pending["symbol"],
                               cause="unresolved_sale", debit=pending["debit"])
            break
        symbol = row[feed]
        info = dict(**base,decision=stamp(d),symbol=symbol)
        used = ""
        if not symbol:
            status = "blank"
        elif pending is not None:
            status = "busy"
        elif d+25*H >= end:
            status = "late"
        elif cash/10 < CAP:
            status = "lower_cap"
            problem = dict(**info,cause=status,cap=cash/10,debit=D(0))
        else:
            ref = quotes.get((feed,micro,d,symbol))
            if ref is None:
                status = "missing"
                problem = dict(**info,cause="absent_price",debit=D(0))
            else:
                used = ref["origin"]
                status = ref["status"]
                if status == "ok":
                    pending = dict(**info,entry=ref["entry"],exit=ref["exit"],reason=ref["reason"])
                    pending.update({k:D(ref[k]) for k in MONEY})
                    assert pending["debit"] <= CAP <= cash/10
                    cash -= pending["debit"]
                    status = "bought"
                else:
                    assert status in ("close","open")
        reviewed.append(dict(**info,status=status,used=used))
        states[status] += 1
        if problem:
            break
    outstanding = pending["debit"] if pending is not None else D(0)
    assert cash + outstanding == 8 + sum(earnings.values())
    assert states["bought"] == len(sold) + int(pending is not None)
    top = max([D(0),*earnings.values()])
    name = min((s for s,x in earnings.items() if x == top and top>0),default="")
    account = dict(**base,sales=len(sold),cash="" if problem else cash,passive=control[1],
                   no_best="" if problem else cash-best,no_asset="" if problem else cash-top,
                   top="" if problem else name,missing=int(bool(problem)),unresolved=int(pending is not None),
                   control=control[0],positive=sum(r["net"]>0 for r in sold),
                   stops=sum(r["reason"]=="stop" for r in sold),gross=gross,
                   cost=gross-sum(earnings.values()),drawdown=draw,
                   refused_close=states["close"],refused_open=states["open"],
                   no_zec="" if problem else cash-earnings["ZEC"],outstanding_debit=outstanding,
                   remaining_cash=cash,problem=problem.get("cause",""))
    return account,sold,reviewed,problem


def csv_bytes(rows, fields=None):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields or list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("ascii")


def original_fields(sale, prices):
    key = sale["feed"], sale["micro"], epoch(sale["decision"]), sale["symbol"]
    original = prices[key]
    assert all(sale[f] == original[f] for f in ("entry","exit","reason"))
    assert all(sale[f] == D(original[f]) for f in MONEY)
    return sale | {f: original[f] for f in LOT_FIELDS}


def run(schedule, parent):
    decisions, original, prices = load_schedule(schedule), controls(), appointments()
    data = {"Accounts":[], "Sales":[], "Reviews":[]}
    gates = {}
    problems = []
    for key in CASES:
        account, sales, reviews, issue = funded(key,decisions[key[0]],original[key],prices)
        data["Accounts"].append(account)
        data["Sales"].extend(original_fields(sale,prices) for sale in sales)
        data["Reviews"].extend(reviews)
        if issue:
            problems.append(issue)
        checks = dict(complete=not issue,cash=not issue and account["cash"]>8,
                      passive=not issue and account["cash"]>account["passive"],
                      control=not issue and account["cash"]>account["control"])
        if key[0] == "full":
            checks.update(sales=len(sales)>=100,no_best=not issue and account["no_best"]>8,
                          no_asset=not issue and account["no_asset"]>8)
        gates["|".join(map(str,key))] = checks
    assert len(data["Accounts"])==8 and (problems or len(data["Reviews"])==9744)
    assert len(data["Sales"])==sum(r["sales"] for r in data["Accounts"])
    usage = Counter(r["used"] for r in data["Reviews"] if r["used"])
    summary = dict(freeze=hashed(HOME / "Freeze.json"),parent=parent,plan=PINS[PLAN],
                   schedule=hashed(schedule),opportunities=PINS[LOTS],control_source=PINS[CONTROLS],
                   checked=len(prices),controls=8,reused_controls=True,pricing=usage,shared_origins=usage,
                   new_keys=0,problems=problems,sizes={k:len(v) for k,v in data.items()},
                   gates=gates,numerical_pass=all(all(g.values()) for g in gates.values()))
    return data,summary


def write(name, content):
    path = HOME / name
    with path.open("xb") as stream:
        stream.write(content)
    assert path.read_bytes() == content
    return hashed(path)


def packed(value):
    return (json.dumps(value, indent=2, sort_keys=True, default=str, allow_nan=False)+"\n").encode("ascii")


def main():
    mode, relative, choice_pin, *extra = sys.argv[1:]
    assert mode in ("seal","save") and len(extra)<=1
    parent = extra[0] if extra else None
    schedule = (TEAM / relative).resolve()
    manifest = packed(frozen(schedule,choice_pin,parent))
    if mode == "seal":
        print(write("Freeze.json",manifest))
        return
    assert manifest == (HOME / "Freeze.json").read_bytes()
    for name in ("Accounts.csv","Sales.csv","Reviews.csv","New.csv","Receipt.json"):
        assert not (HOME / name).exists()
    data, receipt = run(schedule,parent)
    files = {}
    for name, records in data.items():
        fields = HEAD if name=="Sales" else None
        files[name+".csv"] = write(name+".csv",csv_bytes(records,fields))
    receipt["files"] = files
    receipt["new_hash"] = write("New.csv",csv_bytes([],IDENTITY+["cap","status"]+LOT_FIELDS))
    print(write("Receipt.json",packed(receipt)))
    print(receipt["sizes"],receipt["pricing"],receipt["problems"])


if __name__ == "__main__":
    main()
