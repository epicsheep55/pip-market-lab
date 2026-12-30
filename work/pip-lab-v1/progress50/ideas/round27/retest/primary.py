"""One common schedule. Separate execution, settlement and benchmark for each case."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
        and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Use Python 3.12 -B -I -S")
HOME = Path(__file__).resolve().parent
TEAM = HOME.parent
ROOT = HOME.parents[2]
SOURCE = ROOT / "source"
OLD = ROOT / "ideas/round25"
CHOICES = TEAM / "breadth/Choices.csv"
CONTRACT = "9e7fd32f8b772e9d19e4a871a638d8dd0bbb7fc7991aca696f36a0b56c44af38"
PINS = {
    TEAM / "Plan.md": "69bad9eae77526ef266ded0c32037eb6dea4811a880639b85babae975c0770ad",
    CHOICES: "15464961a3d1f5ff270b3d7fb42ea82cba0cf61d4920fa33181bbc5b92d761b4",
    TEAM / "breadth/Receipt.json": "83e725cf67d9c47f1b218be917e62843c4dbcb96ddee1cecea65c76d742d6625",
    OLD / "Agreement.json": "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9",
    SOURCE / "Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    SOURCE / "costs.py": "96ab04fb305a6a9e2889271acafbe25ceca13dfa20f12a98c9547971d6eb316f",
}
sys.path.insert(0, str(HOME))
from daycache import Days, rows


def digest(path):
    assert path == path.resolve() and path.is_relative_to(ROOT)
    with path.open("rb") as file:
        return sha256(file.read()).hexdigest()


def frozen(parent):
    assert digest(TEAM / "Freeze.json") == parent
    for path, pin in PINS.items():
        assert digest(path) == pin, path.name
    paths = (HOME / "primary.py", HOME / "daycache.py", HOME / "test.py", TEAM / "Freeze.json",
             SOURCE / "pick.py", ROOT / "continuation/day.py", ROOT / "continuation/fixed.py",
             ROOT / "timing/prices.py", ROOT / "timing/slots.py", ROOT / "score.py",
             ROOT / "common.py", *PINS)
    return {path.relative_to(ROOT).as_posix():digest(path) for path in paths}


def inputs(c):
    assert c.v.H == 3600 and c.DAY == 86400 and c.TICKET == D(".62")
    assert c.TIMES == {"full": c.v.epoch("2025-08-01"), "restart": c.v.epoch("2026-08-01")}
    assert c.U == c.v.epoch("2026-12-01") and c.TERMS == (0, 200)
    assert set(c.SOURCES2) == {"kucoin", "binance"}
    assert c.data(SOURCE / "Receipt.json")["inputs"] == digest(SOURCE / "Cost-inputs.json")
    assert c.audit() == c.data(SOURCE / "Cost-inputs.json")
    for folder, doc in ((SOURCE, "Receipt.json"), (OLD, "Agreement.json")):
        pins = c.data(folder / doc)["files"]
        for name in ("Accounts.csv", "Sales.csv", "Reviews.csv"):
            assert digest(folder / name) == pins[name], (folder.name, name)
    assert digest(SOURCE / "Picks.csv") == c.data(SOURCE / "Choices.json")["files"]["Picks.csv"]
    schedule = {}
    for t, row, prior in zip(range(c.L,c.U,6*c.H), rows(CHOICES), rows(SOURCE / "Picks.csv"), strict=True):
        assert row["decision"] == prior["decision"] == c.v.iso(t)
        for feed in c.SOURCES2:
            assert row[feed] == prior[feed] and row[feed] in ("", *c.v.TICKERS)
        assert row["consensus"] == (row["kucoin"] if row["kucoin"] == row["binance"] else "")
        schedule[t] = row["consensus"]
    assert len(schedule) == 1948
    assert {w:sum(bool(s) for t,s in schedule.items() if t>=begin)
            for w,begin in c.TIMES.items()} == c.data(TEAM / "Freeze.json")["matched"]
    controls = {}
    for r in rows(SOURCE / "Accounts.csv"):
        if r["mode"] != "daily" or r["signal"] != r["execution"]:
            continue
        key = r["window"], r["execution"], int(r["micro"])
        assert key not in controls and not int(r["missing"]) and not int(r["unresolved"])
        controls[key] = D(r["cash"]), D(r["passive"])
    cases = list(product(c.TIMES, c.SOURCES2, c.TERMS))
    assert len(cases) == 8 and set(controls) == set(cases)
    return schedule, controls, cases


def observe(d, symbol, busy, end):
    if not symbol:
        return "blank"
    if d <= busy:
        return "busy"
    if d + 25*3600 >= end:
        return "late"
    return "quote"


def summary(base, sales, states, problem, control):
    cash = peak = D(8)
    best = gross = draw = D(0)
    earned = Counter()
    for sale in sales:
        cash += sale["net"]
        assert cash == sale["settled"] >= 0
        peak = max(peak, cash)
        draw = max(draw, peak-cash)
        best = max(best, sale["net"])
        earned[sale["symbol"]] += sale["net"]
        gross += sale["gross"]
    top = max([D(0), *earned.values()])
    name = min((s for s in earned if top > 0 and earned[s] == top), default="")
    assert len(sales) == states["bought"] and cash == D(8)+sum(earned.values())
    debit = problem.get("debit", D(0))
    return dict(**base, sales=len(sales), cash="" if problem else cash, passive=control[1],
                no_best="" if problem else cash-best, no_asset="" if problem else cash-top,
                top="" if problem else name, missing=int(bool(problem)), unresolved=int(debit>0),
                control=control[0], positive=sum(x["net"]>0 for x in sales),
                stops=sum(x["reason"]=="stop" for x in sales), gross=gross, cost=gross+8-cash,
                drawdown=draw, refused_close=states["close"], refused_open=states["open"],
                no_zec="" if problem else cash-earned["ZEC"], outstanding_debit=debit,
                remaining_cash=cash-debit, problem=problem.get("cause", ""))


def replay(c, key, schedule, control, days, book):
    window, feed, micro = key
    base = dict(window=window, feed=feed, micro=micro)
    left = c.TIMES[window]
    cash, busy = D(8), left-1
    reviews, sales = [], []
    states = Counter()
    problem = {}
    for d in range(left, c.U, 6*c.H):
        symbol = schedule[d]
        info = dict(**base, decision=c.v.iso(d), symbol=symbol)
        status = observe(d, symbol, busy, c.U)
        used = ""
        if status == "quote":
            cap = c.v.terms(cash)
            try:
                status, rec, used = days.lookup(info, cash, book)
            except c.Absent as err:
                assert D(0) <= err.debit <= cap
                problem = dict(**info, cause=err.what, when=c.v.iso(err.t), debit=err.debit)
                status, used = ("unresolved" if err.debit else "missing"), "withheld"
            if status == "ok":
                busy = c.v.epoch(rec[1])
                cash += rec[8]
                assert cash >= 0
                sales.append(dict(**info, **dict(zip(c.SOLD,rec,strict=True)), settled=cash, cap=cap))
                status = "bought"
            else:
                assert status in ("close", "open", "unresolved", "missing")
        states[status] += 1
        reviews.append(dict(**info, status=status, used=used))
        if problem:
            break
    assert problem or len(reviews) == (c.U-left)//(6*c.H)
    result = summary(base, sales, states, problem, control)
    return result, reviews, sales, problem


def run(c):
    schedule, controls, cases = inputs(c)
    ku, rules, _, _ = c.module["inputs"]()
    days = Days(c, rules)
    days.ledger(SOURCE, "source")
    days.ledger(OLD, "round25")
    checked = len(days.cache)
    assert checked == 2514 and days.counts["source_extensions_excluded"] == 578
    days.older()
    stock = len(days.cache)
    output = {"Accounts": [], "Reviews": [], "Sales": []}
    tests, problems = {}, []
    for feed in ("kucoin", "binance"):
        if feed == "kucoin":
            book = ku
            del ku
        else:
            book = c.alternative()
        assert all(all(t in book[s] for t in range(c.L-168*c.H,c.U,c.H)) for s in c.v.TICKERS)
        for key in cases:
            if key[1] != feed:
                continue
            row, reviews, sales, issue = replay(c, key, schedule, controls[key], days, book)
            output["Accounts"].append(row)
            output["Reviews"].extend(reviews)
            output["Sales"].extend(sales)
            if issue:
                problems.append(issue)
            checks = dict(complete=not issue, cash=not issue and row["cash"]>8,
                          passive=not issue and row["cash"]>row["passive"],
                          control=not issue and row["cash"]>row["control"])
            if key[0] == "full":
                checks.update(sales=len(sales)>=100, no_best=not issue and row["no_best"]>8,
                              no_asset=not issue and row["no_asset"]>8)
            tests["|".join(map(str,key))] = checks
        del book
    assert len(output["Accounts"]) == 8 and (problems or len(output["Reviews"]) == 9744)
    assert len(output["Sales"]) == sum(a["sales"] for a in output["Accounts"])
    assert len(days.new) == days.uses["computed"] + days.uses["withheld"]
    assert days.uses["computed"] == len(days.cache)-stock
    assert days.uses.total() == sum(bool(r["used"]) for r in output["Reviews"])
    receipt = dict(freeze=digest(HOME / "Freeze.json"), parent=digest(TEAM / "Freeze.json"),
                   plan=digest(TEAM / "Plan.md"), schedule=digest(CHOICES),
                   controls=8, reused_controls=True, checked=checked, prior_keys=stock,
                   archive=days.counts, pricing=days.uses, new_keys=len(days.new),
                   problems=problems, sizes={k:len(v) for k,v in output.items()},
                   gates=tests, numerical_pass=all(all(a.values()) for a in tests.values()))
    return output, days.new, receipt


def main():
    mode, = sys.argv[1:]
    assert mode in ("seal", "save")
    pin = HOME / "Freeze.json"
    method = (json.dumps(frozen(CONTRACT), sort_keys=True, indent=2)+"\n").encode()
    if mode == "seal":
        with pin.open("xb") as file:
            file.write(method)
        print(digest(pin))
        return
    assert pin.read_bytes() == method
    for filename in ("Accounts.csv", "Reviews.csv", "Sales.csv", "New.csv", "Receipt.json"):
        assert not (HOME / filename).exists(), filename
    for name, expected in json.loads((TEAM / "Freeze.json").read_bytes())["inputs"].items():
        assert digest(ROOT / name) == expected, name
    sys.path.insert(0, str(SOURCE))
    import costs as c
    assert Path(c.__file__).resolve() == SOURCE / "costs.py"
    output, new, receipt = run(c)
    lead = "window,feed,micro,decision,symbol,"
    empty_sales = (lead + ",".join(c.SOLD) + ",settled,cap\n").encode()
    empty_new = (lead + "cap,status," + ",".join(c.SOLD) + "\n").encode()
    files = {}
    for name, records in output.items():
        assert records or name == "Sales"
        file = name + ".csv"
        files[file] = c.keep(HOME / file, c.table(records) if records else empty_sales, True)
    receipt["files"] = files
    receipt["new_hash"] = c.keep(HOME / "New.csv", c.table(new) if new else empty_new, True)
    print(c.keep(HOME / "Receipt.json", c.pack(receipt), True))
    print(receipt["sizes"], receipt["pricing"], receipt["new_keys"], receipt["problems"])


if __name__ == "__main__":
    main()
