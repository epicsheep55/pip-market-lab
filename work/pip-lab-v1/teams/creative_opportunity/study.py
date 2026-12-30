"""PIP-172 frozen calendar, two long-only alternatives and passive controls."""
from __future__ import annotations
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction as Q
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import statistics
import struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
START, STAKE = 8_000_000, 620_000
COSTS = {"standard": (20, 3100), "stress": (50, 6200)}
DATES = {"majors": ("2024-08", "2025-08", "2026-02", "2026-08"),
         "solana": ("2025-01", "2025-12", "2026-06", "2026-12")}
PLAN = "7708ee8265e076659346b2f76864ef7f72a3446876685dd3657c62bd1027470d"
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def json_bytes(obj):
    return (json.dumps(obj, allow_nan=False, sort_keys=True, indent=2) + "\n").encode()

def write(name, data):
    path = HERE/name
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
    assert path.read_bytes() == data, f"changed output {name}"
    return digest(path)

def seal(mode):
    assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
    gold = json.loads((LAB/"teams/hold_extension/plan.json").read_bytes())["sealed"]["inputs_relative_to_lab"]
    sources = {f"inputs/{g}.{ext}": digest(LAB/f"inputs/{g}.{ext}") for g in DATES for ext in ("json", "bin")}
    assert all(gold[p] == h for p, h in sources.items())
    files = {p: digest(HERE/p) for p in ("study.py", "Plan.md", "test_study.py")}
    assert files["Plan.md"] == PLAN
    target = HERE/"Seal.json"
    if mode == "freeze" and not target.exists():
        write("Seal.json", json_bytes(dict(utc=datetime.now(UTC).isoformat(), sources=sources, files=files)))
    stored = json.loads(target.read_bytes())
    assert stored["sources"] == sources and stored["files"] == files
    return digest(target)

def midnight(ym):
    return int(datetime.fromisoformat(ym + "-01").replace(tzinfo=UTC).timestamp()) // 3600

def iso(h):
    return datetime.fromtimestamp(h*3600, UTC).strftime("%Y-%m-%dT%H:00Z")

class Tape:
    def __init__(self, group):
        meta = json.loads((LAB/f"inputs/{group}.json").read_bytes())
        self.offset = meta["start"]//3600
        self.symbols = meta["symbols"]
        self.n = meta["hours"]
        raw = (LAB/f"inputs/{group}.bin").read_bytes()
        assert meta["sha"] == hashlib.sha256(raw).hexdigest()
        assert len(raw) == self.n * len(self.symbols) * 56
        assert meta["end"] == (self.offset+self.n)*3600
        self.prefix, self.rows = {}, {}
        for j, s in enumerate(self.symbols):
            one = memoryview(raw)[56*j*self.n:56*(j+1)*self.n]
            counts, rows = [0], []
            for o, h, l, c, q, n, buy in struct.iter_unpack("<7d", one):
                if o == 0:
                    assert h == l == c == q == n == buy == 0
                    rows.append(None)
                else:
                    assert 0 < l <= min(o, c) <= max(o, c) <= h and n > 0 and q > 0
                    rows.append((o, l, c))
                counts.append(counts[-1] + int(o == 0))
            self.rows[s], self.prefix[s] = rows, counts
    def valid(self, s, first, after):
        left, right = first-self.offset, after-self.offset
        assert 0 <= left < right <= self.n
        return self.prefix[s][left] == self.prefix[s][right]
    def get(self, s, hour):
        assert 0 <= hour-self.offset < self.n
        return self.rows[s][hour-self.offset]

def clears_stress(gap):
    return math.floor(STAKE*gap*Q(995,1000)**2) > 632400

def choose(closes):
    available = len(closes)
    positives = sum(x[0] > x[7] for x in closes.values())
    out = dict(eligible=available, weekly_up=positives)
    if available < 4:
        return dict(out, state="thin")
    if 2*positives <= available:
        return dict(out, state="breadth")
    past = {s: [x[k]/x[k+1]-1 for k in range(1,29)] for s,x in closes.items()}
    daily = {s: x[0]/x[1] for s,x in closes.items()}
    choices = []
    for s, x in closes.items():
        if x[0] <= x[7] or daily[s] >= 1:
            continue
        ranks = []
        for partner in closes:
            if partner == s:
                continue
            try:
                corr = statistics.correlation(past[s], past[partner])
            except statistics.StatisticsError:
                continue
            if corr > 0:
                ranks.append((-corr, partner))
        if ranks:
            negcorr, peer = min(ranks)
            gap = daily[peer]/daily[s]
            p = closes[peer]
            exact = Q(str(p[0]))*Q(str(x[1]))/(Q(str(p[1]))*Q(str(x[0])))
            if clears_stress(exact):
                choices.append((-gap, s, peer, -negcorr))
    if not choices:
        return dict(out, state="no_pair")
    negative, lag, peer, corr = min(choices)
    worst = min((d,s) for s,d in daily.items())[1]
    return dict(out, state="signal", laggard=lag, peer=peer, correlation=corr,
                catchup=-negative, laggard_daily=daily[lag], peer_daily=daily[peer],
                worst=worst, alternative=lag != worst, candidates=len(choices))

def schedule(tape, start, end):
    cooldown = start-1
    for hour in range(start, end, 24):
        if hour + 97 >= end:
            yield hour, dict(state="too_late")
        elif hour <= cooldown:
            yield hour, dict(state="cooldown")
        else:
            histories = {s: [tape.get(s, hour-1-24*k)[2] for k in range(30)]
                         for s in tape.symbols if tape.valid(s, hour-697, hour)}
            record = choose(histories)
            if record["state"] == "signal":
                cooldown = hour+97
            yield hour, record

def proceeds(price_in, price_out, fee):
    bps, fixed = fee
    raw = STAKE*price_out/price_in
    returned = math.floor(raw*Q(10000-bps,10000)**2)-fixed
    gross = math.floor(raw)-STAKE
    net = returned-STAKE-fixed
    return dict(paid=STAKE+fixed, recovered=returned, gross=gross, net=net, friction=gross-net)

def position(tape, symbol, entry, due, fee, use_stop=True):
    first = tape.get(symbol, entry)
    if first is None:
        return dict(status="no_entry", symbol=symbol, entry=iso(entry))
    raw = Q(str(first[0]))
    threshold = raw*Q(85,100)
    info = dict(symbol=symbol, entry=iso(entry), buy=str(raw), paid=STAKE+fee[1], due=iso(due))
    for h in range(entry, due+1):
        row = tape.get(symbol,h)
        if row is None:
            return dict(info, status="missing_exit", missing=iso(h), gap_on_sale=h==due)
        at_due = h == due
        if at_due or (use_stop and Q(str(row[1])) <= threshold):
            opening = Q(str(row[0]))
            exit_price = opening if at_due else min(opening, threshold)
            kind = "timed" if at_due else "gap_stop" if opening < threshold else "stop"
            details = proceeds(raw, exit_price, fee)
            return {**info, **details, "status":kind, "sold":iso(h), "sale":str(exit_price),
                    "hours":h-entry, "sale_hour":h}
    raise AssertionError("exit not reached")

def run_account(tape, slots, role, fee):
    cash = peak = START
    draw = disjoint = 0
    last = -1
    halted = False
    history = []
    for h, event in slots:
        s = event[role]
        fixed = fee[1]
        row = dict(review=iso(h), symbol=s)
        if halted:
            row["status"] = "after_gap"
        elif STAKE+fixed*2 > min(820_000,cash//10):
            row["status"] = "unaffordable"
        else:
            trade = position(tape, s, h+1, h+97, fee)
            row.update(trade)
            if "paid" in trade:
                cash -= trade["paid"]
            if "net" in trade:
                cash += trade["recovered"]
                peak = max(peak, cash)
                draw = max(draw, peak-cash)
                if h-697 > last:
                    disjoint += 1
                    last = trade["sale_hour"]
            elif trade["status"] == "missing_exit":
                halted = True
        row["cash_left"] = cash
        history.append(row)
    closed = [x for x in history if "net" in x]
    gain = sum(t["net"] for t in closed)
    assert cash == START + gain - sum(x["paid"] for x in history if x["status"] == "missing_exit")
    stats = dict(states=Counter(x["status"] for x in history),
                 signals=len(slots), sales=len(closed), wins=sum(x["net"]>0 for x in closed),
                 entries=sum("paid" in x for x in history), drawdown=draw, disjoint=disjoint,
                 stops=sum(x["status"] != "timed" for x in closed),
                 paid=sum(x.get("paid",0) for x in history), recovered=sum(x["recovered"] for x in closed),
                 gross=sum(x["gross"] for x in closed), costs=sum(x["friction"] for x in closed),
                 net_closed=gain, final=None if halted else cash, cash_left=cash,
                 unique_symbols=len(set(x["symbol"] for x in closed)),
                 sale100=closed[99]["sold"] if len(closed)>=100 else None)
    assert stats["gross"] - stats["costs"] == gain and START-stats["paid"]+stats["recovered"] == cash
    for key, category in (("trade",lambda x:x["entry"]), ("asset",lambda x:x["symbol"]), ("month",lambda x:x["sold"][:7])):
        amounts = Counter()
        for x in closed:
            amounts[category(x)] += x["net"]
        best = max([0,*amounts.values()])
        stats["best_"+key] = dict(value=best, key=min((k for k,v in amounts.items() if v==best and best>0), default=None),
                                 remaining=gain-best if not halted else None)
        if key == "asset":
            stats["by_asset"] = amounts
            stats["count_by_asset"] = Counter(x["symbol"] for x in closed)
    return stats, history

def passive(tape, s, start, end, fee):
    result = position(tape, s, start, end-1, fee, use_stop=False)
    result["final"] = START+result["net"] if "net" in result else None
    result["cash_left"] = START-result.get("paid",0)+result.get("recovered",0)
    return result

def paired(laggards, peers):
    pairs = []
    for x,y in zip(laggards, peers, strict=True):
        assert x["review"] == y["review"]
        if "net" in x and "net" in y:
            pairs.append((x["net"]-y["net"],x,y))
    gap = sum(v for v,x,y in pairs)
    best = max([0,*[v for v,x,y in pairs]])
    return dict(matched=len(pairs), not_both_priced=len(laggards)-len(pairs), gap=gap, largest_improvement=best,
                without_best=gap-best, laggard_ahead=sum(v>0 for v,x,y in pairs),
                diff_exit=sum(x["sold"] != y["sold"] for v,x,y in pairs),
                ahead_but_lost=sum(v>0 and x["net"]<0 for v,x,y in pairs))

def encode_table(rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, keys, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()

def score():
    summary, log, transactions = [], [], []
    for group, times in DATES.items():
        tape = Tape(group)
        a,b,c,d = [midnight(m) for m in times]
        for window, start, end in [("full",a,d),("early",a,b),("validation",b,c),("later",c,d)]:
            label = dict(group=group, window=window)
            sequence = list(schedule(tape, start, end))
            assert len(sequence) == (end-start)//24
            log.extend(dict(label, review=iso(h), **rec) for h,rec in sequence)
            slots = [(h,rec) for h,rec in sequence if rec["state"]=="signal"]
            calendar = dict(days=len(sequence), states=Counter(x["state"] for h,x in sequence),
                            incomplete_histories=sum(7-x["eligible"] for h,x in sequence if "eligible" in x),
                            different_from_worst=sum(x["alternative"] for h,x in slots),
                            unique_pairs=len({(x["laggard"],x["peer"]) for _,x in slots}))
            for cost, fee in COSTS.items():
                case = dict(label, cost=cost, calendar=calendar)
                rows = {}
                for role in ("laggard","peer"):
                    case[role], rows[role] = run_account(tape, slots, role, fee)
                    transactions.extend(dict(label, cost=cost, arm=role, **x) for x in rows[role])
                case["paired"] = paired(rows["laggard"],rows["peer"])
                sol = next(s for s in tape.symbols if s.startswith("SOL"))
                case["sol"] = passive(tape, sol, start+1, end, fee)
                first = next(((h+1,x["symbol"]) for (h,_),x in zip(slots,rows["laggard"],strict=True) if "paid" in x),None)
                case["first"] = passive(tape, first[1], first[0], end, fee) if first else dict(status="unavailable",final=None)
                x = case["laggard"]
                gate = dict(complete=all(case[k]["final"] is not None for k in ("laggard","peer","sol","first")),
                            matched=case["paired"]["not_both_priced"]==0, sales100=x["sales"]>=100,
                            cash=x["final"] is not None and x["final"]>START,
                            paired_robust=case["paired"]["without_best"]>0)
                for benchmark in ("peer","sol","first"):
                    ref = case[benchmark]["final"]
                    gate[benchmark] = ref is not None and x["final"] is not None and x["final"] > ref
                for kind in ("trade","asset","month"):
                    remaining = x["best_"+kind]["remaining"]
                    gate["without_"+kind] = remaining is not None and remaining>0
                case["failed"] = [k for k,v in gate.items() if not v]
                summary.append(case)
    outputs = {"Reviews.csv": write("Reviews.csv", encode_table(log)),
               "Orders.csv": write("Orders.csv", encode_table(transactions)),
               "Results.json": write("Results.json", json_bytes(summary))}
    return dict(daily_rows=len(log), active_rows=len(transactions), scenarios=len(summary), output=outputs)

if __name__ == "__main__":
    mode, = sys.argv[1:]
    assert mode in ("freeze","score")
    receipt = seal(mode)
    if mode == "score":
        outcomes = score()
        write("Receipt.json", json_bytes(dict(seal=receipt, **outcomes)))
        print(json.dumps(outcomes))
    else:
        print(receipt)
