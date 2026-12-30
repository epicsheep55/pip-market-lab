"""PIP-366. Independent reconstruction from five fixed tables, without market access."""
import csv
from datetime import datetime, timedelta, UTC
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PINS = {
    "source/Reviews.csv": "cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
    "source/Picks.csv": "25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "source/Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
    "robustness/round37/Delay.csv": "8b43803cba4c9fe9e450c2dbde7900f57b42f2fb5c7d81721d22a754384bac1d",
    "robustness/round35/Marks.csv": "66bfdbb5dc5de3f72e4a9bbd3fdfe1705b0fd5dc4884e4dbdb3919743f661ebd",
}
OTHER = {"kucoin": "binance", "binance": "kucoin"}
FEES = ("0", "200")
START = datetime(2026, 8, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)
H = timedelta(hours=1)
TICKERS = set("BNB BTC ETH SOL TAO XRP ZEC".split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:00Z")


def raw(filename):
    path = ROOT / filename
    with path.open("rb") as inp:
        require(sha256(inp.read()).hexdigest() == PINS[filename], filename)
    with path.open(encoding="ascii", newline="") as inp:
        for row in csv.DictReader(inp, strict=True):
            if iso(START) <= row["decision"] < iso(END):
                yield row


def index(rows, key):
    data = {}
    for row in rows:
        k = key(row)
        require(k not in data, ("Duplicate", k))
        data[k] = row
    return data


def identity(r):
    return r["signal"], r["micro"], r["decision"]


def original(name):
    return index((r for r in raw(name) if r["window"] == "restart" and r["mode"] == "daily"
                  and r["signal"] == r["execution"]), identity)


def active(orders, when):
    # The opening at this very decision has not happened yet. An earlier
    # position still occupies the entire hour on its recorded sale date.
    candidates = [r for r in orders if r["decision"] < when and r["entry"] <= when <= r["exit"]]
    require(len(candidates) <= 1, "More than one occupied position")
    return candidates[0] if candidates else None


def status(pick, held, decision, order, recorded, cap, fixed):
    if not pick:
        expected = "blank"
    elif held is not None:
        expected = "busy"
    elif decision + 25*H >= END:
        expected = "late"
    elif order is not None:
        require(cap >= F(42,100)*F(1001,1000)+fixed, "Unaffordable purchase")
        expected = "bought"
    else:
        # Gate outcomes are facts from the review, never inferred quotes.
        require(recorded in ("close", "open"), "Missing or unexplained gate result")
        expected = recorded
    require(recorded == expected and (order is not None) == (expected == "bought"), "Status conflict")
    return expected


def validate_schedule(picks, reviews, sales):
    dates = [iso(START+i*6*H) for i in range(488)]
    require(set(picks) == set(dates), "Incomplete nomination calendar")
    require(set(reviews) == set(product(OTHER, FEES, dates)) and sales.keys() <= reviews.keys(),
            "Incomplete reviews or unlinked sales")
    history = {}
    for feed, micro in product(OTHER, FEES):
        orders = []
        fixed = F(int(micro), 10**6)
        balance = F(8)
        for d in dates:
            k = feed, micro, d
            review, order = reviews[k], sales.get(k)
            pick = picks[d][feed]
            require(pick == review["symbol"] and (not pick or pick in TICKERS), "Nomination mismatch")
            held = active(orders, d)
            cap = min(F(62,100), balance/10)
            t = datetime.fromisoformat(d)
            state = status(pick, held, t, order, review["status"], cap, fixed)
            history[k] = pick, state, held, cap
            if order is None:
                continue
            require(order["symbol"] == pick and order["entry"] == iso(t+H), "Wrong entry")
            reason = order["reason"]
            require((reason == "time" and order["exit"] == iso(t+25*H)) or
                    (reason == "stop" and order["entry"] <= order["exit"] < iso(t+25*H)), "Exit timing")
            q, buy, sell, debit, credit, net = (F(order[x]) for x in ("units","buy","sell","debit","credit","net"))
            require(min(q, buy, sell, credit) > 0 and q*buy >= F(42,100)
                    and debit <= cap == F(order["cap"]), "Unfunded or unpriced purchase")
            require(q*buy*F(1001,1000)+fixed == debit and q*sell*F(999,1000)-fixed == credit,
                    "Price arithmetic")
            require(credit-debit == net and balance+net == F(order["settled"]), "Settlement conflict")
            # No review can buy while held, so this is the next free balance.
            balance += net
            orders.append(order)
        require(len(orders) == 35, "Unexpected purchase count")
    return history


def links(history, sales):
    # Work chronologically. Every earlier opposing purchase has already
    # been classified before it can explain the current decision.
    out = {}
    for key in sorted(sales, key=lambda x:x[2]):
        feed, micro, d = key
        order = sales[key]
        opposite = OTHER[feed], micro, d
        other = sales.get(opposite)
        pick, state, held, cap = history[opposite]
        shared = other is not None and (order["symbol"], order["entry"]) == (other["symbol"], other["entry"])
        root, depth = d, 0
        if shared:
            cause, root = "shared", ""
        elif pick != order["symbol"]:
            cause = "nomination"
        elif state == "busy":
            require(held is not None and held["decision"] < d, "Missing earlier position")
            cause = "occupancy"
            prior = identity(held)
            earlier = out[prior]
            root, depth = earlier["root"], 1+int(earlier["depth"])
            if not root:
                sibling = sales[feed, micro, held["decision"]]
                require(sibling["exit"] < d <= held["exit"], "Shared slot cannot explain occupancy")
                root = held["decision"]
        elif state in ("close", "open"):
            insufficient = cap < F(42,100)*F(1001,1000)+F(int(micro),10**6)
            cause = "cash" if insufficient else ("size" if state == "close" else "execution_price")
        else:
            require(state == "late", "Unresolved review")
            cause = "horizon"
        out[key] = dict(pair="shared" if shared else "unshared", other_pick=pick, other_status=state,
                        cause=cause, root=root, depth=str(depth),
                        **{"active_"+k: held[k] if held else "" for k in ("decision","symbol","exit")})
    return out


def reconstruct():
    picks = index(raw("source/Picks.csv"), lambda r:r["decision"])
    reviews, sales = original("source/Reviews.csv"), original("source/Sales.csv")
    history = validate_schedule(picks, reviews, sales)
    fields = links(history, sales)
    delays = index(raw("robustness/round37/Delay.csv"), lambda r:(r["feed"],r["decision"],r["symbol"]))
    marks = index(raw("robustness/round35/Marks.csv"),
                  lambda r:(r["feed"],r["micro"],r["decision"],r["symbol"],int(r["horizon"])))
    rows = []
    for key, row in sales.items():
        feed, micro, d = key
        symbol = row["symbol"]
        gap = delays[feed,d,symbol]
        t = datetime.fromisoformat(d)
        require((gap["previous_bar"],gap["signal_bar"],gap["entry"]) ==
                (iso(t-2*H),iso(t-H),row["entry"]), "Timing record mismatch")
        each = {h: marks[feed,micro,d,symbol,h] for h in (1,4,12,24)}
        rows.append(dict(row, **fields[key], c1=gap["c1"], o1=gap["o1"], marks=each))
    return rows


def movements(row):
    q, debit, close, opening = (F(row[k]) for k in ("units", "debit", "c1", "o1"))
    require(min(q, debit, close, opening) > 0, "Missing time or quantity")
    delay = q*(opening-close)
    stopped = None
    for h in (1,4,12,24):
        mark = row["marks"][h]
        require((mark["feed"], mark["micro"], mark["decision"], mark["symbol"], mark["entry"]) ==
                (row["signal"], row["micro"], row["decision"], row["symbol"], row["entry"])
                and int(mark["horizon"]) == h and all(F(row[k]) == F(mark[k]) for k in ("units","buy","debit")),
                "Mismatched holding mark")
        raw_exit, gross, sale, credit, net = (F(mark[k]) for k in ("raw_exit","gross","sell","credit","net"))
        require(q*(raw_exit-opening) == gross and delay+gross == q*(raw_exit-close), "Gross arithmetic")
        require(q*sale*F(999,1000)-F(int(row["micro"]),10**6) == credit
                and credit-debit == net and net <= gross, "Mark settlement")
        state = (mark["exit"],mark["reason"],raw_exit,sale,gross,credit,net)
        limit = iso(datetime.fromisoformat(row["entry"])+h*H)
        require((mark["reason"] == "time" and mark["exit"] == limit) or
                (mark["reason"] == "stop" and row["entry"] <= mark["exit"] < limit), "Mark timing")
        if stopped is not None:
            require(stopped == state, "Stop changed later")
        elif mark["reason"] == "stop":
            stopped = state
        if h == 24:
            require(all(mark[k] == row[k] for k in ("exit","reason"))
                    and all(F(mark[k]) == F(row[k]) for k in ("sell","credit","net","gross")),
                    "Changed final result")
    return delay, F(row["marks"][1]["gross"]), F(row["marks"][24]["net"])


def dollars(value):
    n = abs(value)*10**12
    require(n.denominator == 1, "Unexpected dollar precision")
    a, b = divmod(n.numerator, 10**12)
    return ("-" if value<0 else "") + f"{a}.{b:012d}"


def compare(rows, expected):
    submitted, reference = index(rows, identity), index(expected, identity)
    require(submitted.keys() == reference.keys(), "Incomplete or extra sales")
    for key, ref in reference.items():
        for field, value in ref.items():
            require(submitted[key].get(field) == value, ("Row discrepancy", key, field))
    result = {}
    for f, m in product(OTHER, FEES):
        group = [r for (feed, fee, d), r in submitted.items() if (feed,fee) == (f,m)]
        totals, roots = [F(0)]*3, set()
        count = 0
        for row in group:
            values = movements(row)
            if row["pair"] == "unshared":
                count += 1
                roots.add(row["root"])
                totals = [a+b for a,b in zip(totals,values)]
        require(len(group) == 35 and count == 8 and "" not in roots, "Incorrect cohorts")
        result[f+"|"+m] = dict(n=len(group), shared=len(group)-count, unshared=count, roots=len(roots),
                              **dict(zip(("wait","gross1","net24"),map(dollars,totals))))
    return result


def analyze(rows):
    return compare(rows, reconstruct())
