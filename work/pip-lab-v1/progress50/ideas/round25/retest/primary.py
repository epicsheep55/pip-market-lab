"""One weekly debit limit, with matched original daily accounts as controls."""
from collections import Counter, defaultdict
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Use Python 3.12 -B -I -S")

HOME = Path(__file__).resolve().parent
ROOT = HOME.parents[2]
SOURCE = ROOT / "source"
PLAN = "7027ae8cd9cdec1c8c1cd4434449473190423bcfcbbab574ae97430f125fb1ca"
ORIGINAL = "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9"
ENGINE = "96ab04fb305a6a9e2889271acafbe25ceca13dfa20f12a98c9547971d6eb316f"
CONTRACT = "9b2ff20845193e0fbb29b409779136c4395d72d9430372c456851908b64f60de"
sys.path.insert(0, str(HOME))
from rolling import Rolling, precheck


def method():
    def digest(p):
        return sha256(p.read_bytes()).hexdigest()
    assert digest(HOME.parent / "Plan.md") == PLAN
    assert digest(SOURCE / "costs.py") == ENGINE
    assert digest(HOME.parent / "Freeze.json") == CONTRACT
    files = (HOME / "primary.py", HOME / "rolling.py", HOME.parent / "Plan.md",
             HOME.parent / "Freeze.json", SOURCE / "costs.py", SOURCE / "pick.py", ROOT / "continuation/day.py",
             ROOT / "continuation/fixed.py", ROOT / "timing/prices.py",
             ROOT / "timing/slots.py", ROOT / "score.py", ROOT / "common.py")
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in files}


def sources(c):
    assert c.hashed(SOURCE / "Receipt.json") == ORIGINAL
    result = c.data(SOURCE / "Receipt.json")
    assert result["inputs"] == c.hashed(SOURCE / "Cost-inputs.json")
    assert c.audit() == c.data(SOURCE / "Cost-inputs.json")
    for name in ("Accounts", "Sales", "Reviews"):
        file = name + ".csv"
        assert c.hashed(SOURCE / file) == result["files"][file]
    assert c.hashed(SOURCE / "Picks.csv") == c.data(SOURCE / "Choices.json")["files"]["Picks.csv"]
    assert c.v.H == 3600 and c.DAY == 86400 and c.TICKET == D(".62")
    assert c.TIMES == {"full": c.v.epoch("2025-08-01"), "restart": c.v.epoch("2026-08-01")}
    assert c.U == c.v.epoch("2026-12-01") and c.TERMS == (0, 200)
    assert set(c.SOURCES2) == {"kucoin", "binance"}
    order = list(product(c.TIMES, c.SOURCES2, c.TERMS))
    picks = {}
    for r in c.rows(SOURCE / "Picks.csv"):
        t = c.v.epoch(r["decision"])
        assert t not in picks and c.v.iso(t) == r["decision"]
        assert all(r[feed] in ("", *c.v.TICKERS) for feed in c.SOURCES2)
        picks[t] = r
    assert list(picks) == list(range(c.L, c.U, 6*c.H))
    accounts = {}
    reviews, sales = defaultdict(dict), defaultdict(dict)
    for name, dest in (("Accounts", accounts), ("Reviews", reviews), ("Sales", sales)):
        for r in c.rows(SOURCE / (name + ".csv")):
            if r["mode"] != "daily" or r["signal"] != r["execution"]:
                continue
            key = (r["window"], r["signal"], int(r["micro"]))
            assert key in order
            if name == "Accounts":
                assert key not in accounts
                accounts[key] = r
            else:
                stamp = r["decision"]
                assert stamp not in dest[key]
                assert picks[c.v.epoch(stamp)][key[1]] == r["symbol"]
                dest[key][stamp] = r
    assert set(order) == set(accounts) == set(reviews)
    return order, picks, accounts, reviews, sales


def cache_key(c, lot, cap):
    return lot if cap == c.TICKET else lot + (cap,)


def validate(c, rec, decision, micro, cap, rule):
    c.integrity(rec, c.v.iso(decision), micro)
    entry, exit_time, why, q, buy, sell, debit, credit, net, gross = rec
    e, last = c.v.epoch(entry), c.v.epoch(exit_time)
    assert e == decision + c.H and e <= last <= e + c.DAY < c.U
    assert (why == "time") == (last == e+c.DAY)
    assert buy % rule.tick == sell % rule.tick == 0
    assert not c.v.bounds(rule, buy, q, False) and not c.v.bounds(rule, sell, q, False)
    stress = c.v.ticked(buy * c.v.STOP, rule, 10, False)
    assert not c.v.bounds(rule, stress, q, False)
    assert debit <= cap < debit + rule.step * buy * (1 + c.v.FEE)
    return last


def measure(base, states, sales, passive, control, problem):
    cash = peak = D(8)
    best = gross = draw = D(0)
    earned = Counter()
    for r in sales:
        cash += r["net"]
        assert cash == r["settled"] >= 0
        best = max(best, r["net"])
        peak = max(peak, cash)
        draw = max(draw, peak - cash)
        gross += r["gross"]
        earned[r["symbol"]] += r["net"]
    top = max([D(0), *earned.values()])
    name = min((s for s in earned if earned[s] == top and top > 0), default="")
    assert cash == D(8) + sum(earned.values()) and len(sales) == states["bought"]
    debit = problem.get("debit", D(0))
    withheld = bool(problem)
    result = dict(**base, sales=len(sales), cash="" if withheld else cash, passive=passive,
                  no_best="" if withheld else cash-best, no_asset="" if withheld else cash-top,
                  top="" if withheld else name, missing=int(withheld), unresolved=int(debit > 0),
                  control=control, positive=sum(r["net"] > 0 for r in sales),
                  stops=sum(r["reason"] == "stop" for r in sales), gross=gross,
                  cost=gross+8-cash, drawdown=draw, budget=states["budget"],
                  refused_close=states["close"], refused_open=states["open"],
                  no_zec="" if withheld else cash-earned["ZEC"], outstanding_debit=debit,
                  remaining_cash=cash-debit, problem=problem.get("cause", ""))
    return result


def replay(c, key, picks, control, rules, passive, cache, *, source=None, market=None):
    window, feed, micro = key
    base = dict(window=window, feed=feed, micro=micro)
    limit = None if source is not None else Rolling()
    left = c.TIMES[window]
    cash, busy = D(8), left-1
    reviews, sales = [], []
    states = Counter()
    problem = {}
    if source is not None:
        flags, trades = source
        assert list(flags) == [c.v.iso(t) for t in range(left, c.U, 6*c.H)]
    for d in range(left, c.U, 6*c.H):
        stamp, symbol = c.v.iso(d), picks[d][feed]
        info = dict(**base, decision=stamp, symbol=symbol)
        status = precheck(limit, d, symbol, busy, c.U)
        origin = ""
        if status == "quote":
            cap = c.v.terms(cash)
            lot = (feed, micro, stamp, symbol)
            rule = rules[symbol]
            if source is not None:
                why = flags[stamp]["status"]
                assert why in ("bought", "close", "open")
                status = "ok" if why == "bought" else why
                rec = c.norm(trades[stamp]) if status == "ok" else None
                origin = "source_day"
                old = cache.setdefault(cache_key(c, lot, cap), (status, rec, origin))
                assert old[:2] == (status, rec), (key, stamp, "conflicting day lot")
            else:
                try:
                    status, rec, origin = c.initial(market, rule, lot, cash, cache)
                except c.Absent as err:
                    assert D(0) <= err.debit <= cap
                    if err.debit:
                        limit.funded(symbol, d+c.H, err.debit)
                    problem = dict(**info, cause=err.what, when=c.v.iso(err.t), debit=err.debit)
                    status = "unresolved" if err.debit else "missing"
                    origin = "withheld"
            if status == "ok":
                busy = validate(c, rec, d, micro, cap, rule)
                if limit is not None:
                    limit.funded(symbol, d+c.H, rec[6])
                cash += rec[8]
                assert cash >= 0
                sales.append(dict(**info, **dict(zip(c.SOLD, rec, strict=True)), settled=cash, cap=cap))
                if source is not None:
                    old = trades[stamp]
                    assert old["symbol"] == symbol and not int(old["extended"])
                    assert D(old["cap"]) == cap and D(old["settled"]) == cash
                status = "bought"
            else:
                assert status in ("close", "open", "unresolved", "missing")
        if source is not None:
            assert status == flags[stamp]["status"] and (stamp in trades) == (status == "bought")
        reviews.append(dict(**info, status=status, used=origin))
        states[status] += 1
        if problem:
            break
    if not problem:
        assert len(reviews) == (c.U-left)//(6*c.H)
    row = measure(base, states, sales, passive, D(control["cash"]), problem)
    if source is not None:
        assert list(trades) == [r["decision"] for r in sales]
        assert not int(control["extensions"]) and not int(control["missing"]) and not int(control["unresolved"])
        assert control["top"] == row["top"]
        for field in ("sales cash passive no_best no_asset positive stops gross cost drawdown "
                      "missing unresolved refused_close refused_open no_zec").split():
            assert D(control[field]) == row[field], (key, field)
    return row, sales, reviews, problem


def add_archive(c, cache, rules):
    """Accept only exact daily terms, regardless of which proposal first priced them."""
    before = len(cache)
    for r in c.rows(SOURCE / "Sales.csv"):
        if int(r["extended"]):
            continue
        rec = c.norm(r)
        cap = D(r["cap"])
        assert cap == c.v.terms(D(r["settled"])-rec[8])
        lot = (r["execution"], int(r["micro"]), r["decision"], r["symbol"])
        validate(c, rec, c.v.epoch(lot[2]), lot[1], cap, rules[lot[3]])
        old = cache.setdefault(cache_key(c, lot, cap), ("ok", rec, "source_day"))
        assert old[:2] == ("ok", rec)
    stock = len(cache)
    prior = c.previous()[0]
    for key, item in prior.items():
        old = cache.setdefault(key, item)
        assert old[:2] == item[:2], key
    return dict(matched_keys=before, additional_source_keys=stock-before,
                additional_prior_keys=len(cache)-stock)


def run(c):
    order, picks, accounts, flags, originals = sources(c)
    ku, rules, _, _ = c.module["inputs"]()
    markets = {"kucoin": ku, "binance": c.alternative()}
    for book in markets.values():
        assert all(all(t in book[s] for t in range(c.L-168*c.H, c.U, c.H)) for s in c.v.TICKERS)
    passive = c.references(markets, rules)
    cache = {}
    controls = Counter()
    for key in order:
        prior, sold, reviews, issue = replay(c, key, picks, accounts[key], rules, passive[key], cache,
                                            source=(flags[key], originals[key]))
        assert not issue and prior["cash"] == prior["control"]
        controls.update(accounts=1, reviews=len(reviews), sales=len(sold))
    assert controls["accounts"] == 8 and controls["reviews"] == 9744
    reuse = add_archive(c, cache, rules)
    usage = Counter()
    problems = []
    output = {"Accounts": [], "Reviews": [], "Sales": []}
    tests = {}
    for key in order:
        row, sold, reviews, issue = replay(c, key, picks, accounts[key], rules, passive[key], cache,
                                          market=markets[key[1]])
        if issue:
            problems.append(issue)
        output["Accounts"].append(row)
        output["Reviews"].extend(reviews)
        output["Sales"].extend(sold)
        usage.update(r["used"] for r in reviews if r["used"])
        conditions = dict(complete=not issue, cash=not issue and row["cash"] > 8,
                          passive=not issue and row["cash"] > row["passive"],
                          control=not issue and row["cash"] > row["control"])
        if key[0] == "full":
            conditions.update(sales=len(sold)>=100, no_best=not issue and row["no_best"]>8,
                              no_asset=not issue and row["no_asset"]>8)
        tests["|".join(map(str, key))] = conditions
    assert problems or len(output["Reviews"]) == 9744
    assert len(output["Sales"]) == sum(r["sales"] for r in output["Accounts"])
    receipt = dict(freeze=c.hashed(HOME / "Freeze.json"), parent=CONTRACT, plan=PLAN,
                   source=ORIGINAL, controls=controls, archive=reuse, pricing=usage,
                   sizes={name:len(rows) for name, rows in output.items()}, problems=problems,
                   gates=tests, numerical_pass=all(all(gates.values()) for gates in tests.values()))
    return output, receipt


def main():
    op, = sys.argv[1:]
    assert op in ("seal", "save", "verify")
    freeze = HOME / "Freeze.json"
    manifest = (json.dumps(method(), sort_keys=True, indent=2) + "\n").encode("ascii")
    if op == "seal":
        with freeze.open("xb") as f:
            f.write(manifest)
        print(sha256(manifest).hexdigest())
        return
    assert freeze.read_bytes() == manifest
    for rel, pin in json.loads((HOME.parent / "Freeze.json").read_bytes())["inputs"].items():
        assert sha256((ROOT / rel).read_bytes()).hexdigest() == pin, rel
    if op == "save":
        assert not any((HOME / f).exists() for f in ("Accounts.csv", "Reviews.csv", "Sales.csv", "Receipt.json"))
    sys.path.insert(0, str(SOURCE))
    import costs as c
    assert Path(c.__file__).resolve() == SOURCE / "costs.py"
    output, receipt = run(c)
    files = {}
    for name, records in output.items():
        if records:
            content = c.table(records)
        else:
            assert name == "Sales"
            content = ("window,feed,micro,decision,symbol," + ",".join(c.SOLD) + ",settled,cap\n").encode()
        file = name + ".csv"
        files[file] = c.keep(HOME / file, content, op == "save")
    receipt["files"] = files
    print(c.keep(HOME / "Receipt.json", c.pack(receipt), op == "save"))
    print(receipt["controls"], receipt["sizes"], receipt["pricing"], receipt["problems"])


if __name__ == "__main__":
    main()
