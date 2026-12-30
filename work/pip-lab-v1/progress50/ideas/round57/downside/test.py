"""PIP-419. Independent Decimal sizing by explicit enumeration on invented inputs."""
from collections import Counter
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path


folder = Path(__file__).resolve().parent
gate = folder.parent / "breadth" / "gate.py"
plan = folder.parent / "Plan.md"
pin = sha256(gate.read_bytes()).hexdigest()
assert sha256(plan.read_bytes()).hexdigest() == "f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139"
assert pin == "d87378f5f81d660fcb1c5a759d56b4c41d621c622f63aee5425d5329a7de1496"
print("Gate SHA-256", pin)
api = run_path(str(gate))
guard, evaluate = api["guard"], api["evaluate"]
names = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
target = names[1]
fields = ("units", "buy", "sell", "debit", "credit", "net")
counts = Counter()


def terms(**updates):
    raw = dict(minimum=".01", maximum="100", step="1", tick=".0001",
               quote_min=".10", quote_max="100", min_funds=".10")
    raw.update(updates)
    return {k: D(v) for k, v in raw.items()}


def reference(r, earlier, later, fee):
    # All fixture values use few enough digits for exact products at this precision.
    with localcontext() as ctx:
        ctx.prec = 120
        fixed = D(fee).scaleb(-6)
        increment = r["tick"]
        buy = (earlier * D("1.001") / increment).to_integral_value(rounding=ROUND_CEILING)*increment
        def bid(price):
            return (price * D(".999") / increment).to_integral_value(rounding=ROUND_FLOOR)*increment
        units = D(0)
        while (units+r["step"]) * buy * D("1.001") + fixed <= D(".62"):
            units += r["step"]
            assert units <= 10
        def legal(price):
            return (price > 0 and r["minimum"] <= units <= r["maximum"]
                    and r["quote_min"] <= units*price <= r["quote_max"]
                    and units*price >= r["min_funds"])
        empty = dict.fromkeys(fields, "")
        if units*buy < D(".42") or not legal(buy) or not legal(bid(buy*D(".85"))):
            return dict(status="buy", **empty)
        sell = bid(later)
        if not legal(sell):
            return dict(status="sell", **empty)
        debit = units*buy + units*buy/1000 + fixed
        credit = units*sell - units*sell/1000 - fixed
        return dict(status="pass" if credit-debit > 0 else "nonpositive",
                    units=units, buy=buy, sell=sell, debit=debit, credit=credit, net=credit-debit)


def history(old, new, dip=None):
    seq = [D(old)] * 167 + [D(new)]
    if dip is not None:
        seq[-12] = D(dip)
    return dict.fromkeys(names, (D(1),)*168) | {target: tuple(seq)}


def check(group, prior, latest, statuses=None, **kwargs):
    rule = terms(**kwargs)
    p, z = D(prior), D(latest)
    refs = [reference(rule, p, z, fee) for fee in (0, 200)]
    base, extra = (rec["status"] for rec in refs)
    if statuses is not None:
        assert (base, extra) == statuses, (group, prior, latest, kwargs, base, extra)
    with localcontext() as ctx:
        ctx.prec = 4
        rank, rows = evaluate(history(p, z), target, {target: rule})
    expected = target if base == extra == "pass" else ""
    assert rank == dict(candidate=target, base=base, extra=extra, winner=expected)
    assert len(rows) == 2
    for fee, row, ref in zip((0, 200), rows, refs, strict=True):
        assert row == dict(symbol=target, micro=fee, prior=p, latest=z, **ref), (group, row, ref)
        assert guard(rule, p, z, fee) == ref
    counts[group] += 1
    return rows


both = lambda status: (status, status)
tie = check("fee boundary", ".4990", ".5011", both("nonpositive"))
assert tie[0]["debit"] == tie[0]["credit"] == D(".4999995")
assert tie[1]["net"] == D("-.0004")
charged = check("fee boundary", ".4988", ".5013", ("pass", "nonpositive"))
assert charged[1]["credit"] == charged[1]["debit"] == D(".4999993")
assert charged[0]["net"] == D(".0004")
print("Break-even debits", tie[0]["debit"], charged[1]["debit"])
for move in (-1, 0, 1):
    last = D(".5010010010011") + D("1e-12")*move
    expected = ("pass" if move == 1 else "nonpositive", "nonpositive")
    fine = check("fine tick", ".4990009990009", last, expected, tick="1e-12")
    assert fine[0]["net"] == D("9.99e-13")*move
check("fee boundary", ".4988", ".5014", both("pass"))
check("fee boundary", ".4990", ".5012", ("pass", "nonpositive"))
check("fee boundary", ".61865", ".6400", ("pass", "buy"))

lots = check("lot changes", ".4949", ".5100", both("pass"), step=".25")
assert [x["units"] for x in lots] == [D("1.25"), D(1)]
check("lot changes", ".4949", ".5100", ("sell", "pass"), step=".25", quote_max=".625")
check("lot changes", ".4949", ".5100", ("buy", "pass"), step=".25", maximum="1")
check("lot changes", ".4949", ".5100", ("pass", "buy"), step=".25", minimum="1.25")
print("Same prior close 0.4949, units by fee", lots[0]["units"], lots[1]["units"])

check("principal floor", ".4195", ".45", both("pass"))
check("principal floor", ".4194", ".45", both("buy"))
for key in ("quote_min", "min_funds"):
    check("stress floor", ".4990", ".51", both("pass"), **{key: ".4241"})
    check("stress floor", ".4990", ".51", both("buy"), **{key: ".4241001"})
    check("resale bounds", ".4990", ".41", both("nonpositive"), **{key: ".4095"})
    check("resale bounds", ".4990", ".41", both("sell"), **{key: ".4095001"})
check("resale bounds", ".4990", ".51", both("pass"), quote_max=".5094")
check("resale bounds", ".4990", ".51", both("sell"), quote_max=".5093999")
check("resale bounds", ".4990", ".00001", both("sell"))
check("priority", ".4194", ".00001", both("buy"))

# Exercise the same six output fields against independently enumerated lots.
for start, end, step, tick in product(
        (".4194", ".4195", ".4949", ".499", ".50", ".50000000000000001", ".61865"),
        (".38", ".49999999999999999", ".50", ".5011", ".5012", ".51", ".68"),
        ("1", ".25", ".03"), (".0001", ".00025", ".001")):
    check("price and increment grid", start, end, step=step, tick=tick)

for prior, latest in ((".499", ".5100"), (".499", ".5011"), (".4194", ".45")):
    normal = evaluate(history(prior, latest), target, {target: terms()})
    altered = evaluate(history(prior, latest, ".01"), target, {target: terms()})
    assert normal == altered
    counts["intermediate plunge ignored"] += 1
assert evaluate(history(".499", ".51"), "", {}) == (
    dict(candidate="", base="blank", extra="blank", winner=""), [])
counts["blank"] += 1


def invalid(fn, *args):
    try:
        fn(*args)
    except ValueError:
        counts["invalid"] += 1
        return
    raise AssertionError("Invalid input accepted")


for value in (None, D("NaN"), D("Infinity"), D(0), D(-1)):
    for i in (-25, -1):
        data = history(".499", ".51")
        sequence = list(data[target])
        sequence[i] = value
        data[target] = tuple(sequence)
        invalid(evaluate, data, target, {target: terms()})
for key in terms():
    broken = terms()
    del broken[key]
    invalid(guard, broken, D(".499"), D(".51"), 0)
for bad in (terms(step="0"), terms(tick="0"), terms(maximum=".001"), terms(quote_max=".01")):
    invalid(guard, bad, D(".499"), D(".51"), 0)
assert sha256(gate.read_bytes()).hexdigest() == pin
for group, n in counts.items():
    print(group, n)
print("Total synthetic scenarios", sum(counts.values()))
