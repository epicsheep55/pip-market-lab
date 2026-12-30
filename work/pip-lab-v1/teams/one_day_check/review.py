"""Independent PIP-301 review. No price exports or requests."""
import csv
import datetime as dt
from fractions import Fraction
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
OLD = HERE.parent / "company_only" / "independent"
REF = LAB / "one_day" / "Plan.md"
ORIGINAL = {"drift": "original", "qqq": "qqq", "cash": "cash"}
STRATEGIES = ("original", "screen", "dilute", "turn1", "turn2", "turn3", "turn4", "qqq", "cash")
PLAN_SHA = "576d8aaed32fca3a663487afecaa20e8d78fbcb54ceadfeb755357f732c682a1"
PRIOR_SHA = "984772e3596e7fe8dc5b1af0e0c1c9ca679b3ab6f9053adbab4cd71d21dc8844"
REBUILT_SHA = "c784d113071e03b55bd43a6be0210c76cf3f931196e962146a8c445adcf84072"


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    check(path.resolve() == path and path.is_relative_to(LAB), "location")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def as_json(path):
    return json.loads(path.read_bytes())


check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
      and sys.version_info[:2] == (3, 12), "Python 3.12 -B -I -S required")
check(digest(REF) == PLAN_SHA and digest(OLD / "Seal.json") == PRIOR_SHA
      and digest(OLD / "Rebuilt.json") == REBUILT_SHA, "earlier source changed")
for name, h in as_json(OLD / "Seal.json")["files"]["own"].items():
    check(digest(OLD / name) == h, "earlier program changed")
sys.path.insert(0, str(OLD))
import core
import replicate


def manifest():
    pinned = core.verify_inputs()
    check(pinned == as_json(OLD / "Seal.json")["files"]["files"], "PIP-287 dependencies")
    for name in ("Accounts", "Months", "Signals"):
        check(digest(OLD / (name + ".csv")) == as_json(OLD / "Rebuilt.json")["sha256"][name],
              "baseline altered")
    sources = [HERE / "Plan.md", HERE / "review.py", REF, OLD / "Seal.json", OLD / "Rebuilt.json",
               OLD / "Plan.md", OLD / "core.py", OLD / "replicate.py", OLD / "Accounts.csv",
               OLD / "Signals.csv", OLD / "Months.csv"]
    sources.extend(LAB / k for k in pinned)
    return {p.relative_to(LAB).as_posix(): digest(p) for p in sources}


def save(name, obj):
    target = HERE / name
    check(target.parent == HERE and target.resolve() == target, "output path")
    if isinstance(obj, list):
        stream = io.StringIO()
        w = csv.DictWriter(stream, fieldnames=list(obj[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(obj)
        content = stream.getvalue().encode("ascii")
    else:
        content = (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    if not target.exists():
        with target.open("xb") as f:
            f.write(content)
    check(target.read_bytes() == content, "preserving original " + name)
    return digest(target)


def earlier(name):
    with (OLD / (name + ".csv")).open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f))


def rank_changes(prices, names, days):
    pool = set(names)
    for d in days:
        pool.intersection_update(prices[d])
    # Binary64 inputs converted exactly, no rounded annual or daily percentage.
    factors = {s: Fraction(prices[days[-1]][s]) / Fraction(prices[days[0]][s]) for s in pool}
    seq = sorted(pool, key=lambda s: (-factors[s], s))
    check(len(seq) >= 6, "insufficient prior history")
    decision = []
    for i, s in enumerate(seq[:5], 1):
        best = 1
        date = ""
        for prev, today in itertools.pairwise(days):
            gross = Fraction(prices[today][s]) / Fraction(prices[prev][s])
            if gross > best:
                best, date = gross, today
        moved = factors.copy()
        moved[s] /= best
        reranked = sorted(pool, key=lambda other: (-moved[other], other))
        r = reranked.index(s) + 1
        check(r >= i and len(reranked) == len(pool), "rank or roster")
        decision.append(dict(ticker=s, sixth=seq[5], best_day=date, rank_after=r, keep=int(r <= 5),
                             rank_before=i, eligible=len(seq), base=days[0], last=days[-1],
                             observations=len(days)))
    return decision


def allocate(top, mask):
    k = sum(mask)
    check(len(top) == len(set(top)) == len(mask) == 5, "leader count")
    rules = {"original": dict.fromkeys(top, .2), "dilute": dict.fromkeys(top, k/25) if k else {},
             "qqq": {"QQQ": 1.}, "cash": {}}
    for shift in range(5):
        key = "screen" if not shift else f"turn{shift}"
        chosen = {top[(i+shift) % 5] for i in range(5) if mask[i]}
        rules[key] = {s: .2 for s in top if s in chosen}
        check(len(rules[key]) == k, "changed number of slots")
    check(set(rules) == set(STRATEGIES), "missing strategy")
    for s in top:
        check(sum(s in rules[key] for key in STRATEGIES[1:7] if key != "dilute") == k, "rotation")
    for key in STRATEGIES[1:7]:
        check(abs(math.fsum(rules[key].values()) - k/5) < 1e-13, "unequal target exposure")
    return rules


def selections(prices, names):
    ref = {int(x["year"]): x for x in earlier("Signals") if x["group"] == "all"}
    check(len(ref) == 11, "prior selection count")
    plan, signals = {}, []
    for y in range(2016, 2027):
        in_year = [d for d in prices if d.startswith(str(y-1) + "-")]
        base = max(d for d in prices if d.startswith(f"{y-2}-12-"))
        days = [base] + in_year
        check(days[-1] < f"{y}-01-01" and days == sorted(days), "prior history only")
        rows = rank_changes(prices, names, days)
        top = [r["ticker"] for r in rows]
        old = ref[y]
        check(old["base"] == days[0] and old["signal"] == days[-1]
              and int(old["prior_sessions"]) == len(days) and int(old["eligible"]) == rows[0]["eligible"]
              and old["top"].split("+") == top, "PIP-287 ranking")
        plan[y] = allocate(top, [r["keep"] for r in rows])
        signals.extend(dict(year=y, **r) for r in rows)
    return plan, signals


class Meter(core.Ledger):
    """The prior ledger calls reserve once per mark, before final liquidation."""
    def __init__(self, cost, capital):
        super().__init__(cost, capital)
        self.tape = []

    def reserve(self):
        amount = math.fsum(self.hold.values())
        exposure = amount / self.gross()
        check(0 <= exposure <= 1 + 1.e-12, "exposure bounds")
        self.tape.append(exposure)
        return super().reserve()

    def track(self, dates, prices, prev, weights, end):
        count = len(self.tape)
        self.period(dates, prices, prev, weights, exit_all=end)
        check(len(self.tape) == count + len(dates), "missing daily measurement")
        self.rows[-1].update(exposure=math.fsum(self.tape[count:]) / len(dates), sessions=len(dates))


def simulate(prices, calendar, plan, strategy, cost, start, n, capital=40000.):
    book = Meter(cost, capital)
    for index in range(start, start+n):
        days = calendar[index + 13]
        year = int(days[0][:4])
        rebalance = index == start or (days[0][5:7] == "01" and strategy not in ("cash", "qqq"))
        target = plan[year][strategy] if rebalance else None
        book.track(days, prices, calendar[index + 12][-1], target, index == start+n-1)
    row = dict(strategy=strategy, **book.account(), exposure=math.fsum(book.tape) / len(book.tape),
               sessions=len(book.tape), target=capital + 4000*n)
    row["at_pace"] = int(row["cash"] >= row["target"])
    proceeds = math.fsum(v if side == "sell" else -v for _, _, v, side in book.trades)
    check(abs(row["net"] - proceeds + row["fees"]) < 1.e-5, "proceeds")
    check(abs(row["fees"] - len(book.trades) - row["turnover"] * book.rate) < 1.e-5, "ticket cost")
    check(abs(math.fsum(m["sessions"]*m["exposure"] for m in book.rows)
              / row["sessions"] - row["exposure"]) < 1.e-12, "exposure aggregation")
    check((row["buys"] + row["sales"]) == len(book.trades), "ticket count")
    return row, book.rows


def fixtures():
    tests = replicate.artificial()
    # A doubles twice. B has no positive days. G has a hole. All common rivals remain at 1.
    data = {"p": dict.fromkeys("ABCDEFG", 1.), "q": dict.fromkeys("ABCDEF", 1.),
            "r": dict.fromkeys("ABCDEFG", 1.), "s": dict.fromkeys("ABCDEFG", 1.)}
    data["q"]["A"], data["r"]["A"] = 2., 4.
    data["r"]["G"], data["s"]["F"] = 1.e8, 1.e9
    rows = rank_changes(data, set("ABCDEFG"), "pqr")
    check(rows[0]["best_day"] == "q" and rows[0]["rank_after"] == 1
          and rows[1]["best_day"] == "" and rows[1]["rank_after"] == 2
          and rows[4]["sixth"] == "F" and rows[4]["keep"] == 1, "tie or missing day")
    data["q"]["F"], data["r"]["F"] = .01, 5.
    rows = rank_changes(data, set("ABCDEFG"), "pqr")
    check(rows[0]["ticker"] == "F" and rows[0]["rank_after"] == 6 and rows[0]["keep"] == 0,
          "all rivals retained")
    for mask in itertools.product((0, 1), repeat=5):
        w = allocate("ABCDE", mask)
        check(list(w["turn1"]) == [s for j, s in enumerate("ABCDE") if mask[j-1]], "rotation sign")
    prices = {d: {"A": 1., "B": 1.} for d in "pqrst"}
    for c in core.CHARGES:
        trial = Meter(c, 40000.)
        trial.money, trial.hold = 0., {"A": 40000.}
        trial.track("qrst", prices, "p", {"B": 1.}, True)
        check(trial.tape[:3] == [0., 0., 0.] and abs(trial.tape[-1] - 1.) < 1.e-12
              and abs(trial.rows[0]["exposure"] - .25) < 1.e-12 and not trial.hold,
              "measurement between orders and exit")
        trial = Meter(c, 40000.)
        trial.hold, trial.money = {"A": 24000., "B": 16000.}, 0.
        trial.track("qrst", prices, "p", {"B": .4}, True)
        check(abs(trial.tape[0] - 16000./(39999.-24000.*trial.rate)) < 1.e-12,
              "pending receipt counted in gross")
    return tests + ["best-day tie earliest", "nonpositive days blank", "rerank all rivals",
                    "all 32 rotation patterns", "exposure before final liquidation",
                    "exposure includes pending receipt"]


def baseline(accounts, months):
    out = {"rank_years": 11}
    for name, sheet, key, vals, nums in (
        ("Accounts", accounts, ["cost", "start", "months"], ["cash", "net", "fees", "turnover", "worst"],
         ["buys", "sales", "closures", "loss_months", "goal_months"]),
        ("Months", months, ["cost", "month"], ["opening", "closing", "net", "fees", "turnover"],
         ["buys", "sales", "closures"])):
        def idx(r, strategy):
            return (strategy, *(str(r[f]) for f in key))
        lookup = {idx(r, r["strategy"]): r for r in sheet if r["strategy"] in ORIGINAL.values()}
        ref = {idx(r, ORIGINAL[r["strategy"]]): r for r in earlier(name) if r["strategy"] in ORIGINAL}
        check(lookup.keys() == ref.keys() and len(ref) == 6*(230 if name == "Accounts" else 126),
              "baseline scope")
        dollars = fraction = 0.
        for k, r in ref.items():
            row = lookup[k]
            check(all(row[f] == int(r[f]) for f in nums), "baseline counts")
            dollars = max(dollars, *(abs(row[f] - float(r[f])) for f in vals))
            fraction = max(fraction, abs(row["drawdown"] - float(r["drawdown"])))
        check(dollars < 1.e-5 and fraction < 1.e-9, "baseline difference")
        out[name] = dict(rows=len(ref), max_dollars=dollars, max_fraction=fraction)
    return out


def decide(accounts):
    table = {(r["strategy"], r["cost"], r["start"], r["months"]): r for r in accounts}
    check(len(table) == len(accounts) == 4140, "account scope")
    parts = []
    counts = []
    for cost in core.CHARGES:
        for start, length in (("2016-01", 60), ("2021-01", 66)):
            sub = {s: table[(s, cost, start, length)] for s in STRATEGIES}
            original, screen, dilute = [sub[s] for s in STRATEGIES[:3]]
            mean = math.fsum(sub[f"turn{n}"]["cash"] for n in range(1, 5))/4.
            parts.append(dict(cost=cost, start=start, months=length, original=original["cash"],
                              screen=screen["cash"], dilute=dilute["cash"], mean_rotations=mean,
                              vs_dilute=screen["cash"] - dilute["cash"], vs_rotations=screen["cash"] - mean,
                              drawdown_original=original["drawdown"], drawdown_screen=screen["drawdown"],
                              pass_both=screen["cash"] > max(dilute["cash"], mean)))
        for s in STRATEGIES:
            for n in (6, 12, 16, 60, 66, 126):
                rows = [r for r in accounts if (r["strategy"], r["cost"], r["months"]) == (s, cost, n)]
                check(len(rows) == (127-n if n in (12, 16) else 1), "period count")
                counts.append(dict(strategy=s, cost=cost, months=n, trials=len(rows), target=rows[0]["target"],
                                   hits=sum(r["at_pace"] for r in rows), losses=sum(r["net"] < 0 for r in rows),
                                   least=min(r["cash"] for r in rows), most=max(r["cash"] for r in rows)))
    return parts, counts


def score(seal):
    tests = fixtures()
    prices, names, calendar, coverage = core.prices_and_roster()
    plan, signals = selections(prices, names)
    runs = [(0, 126), (0, 60), (60, 66), (120, 6)] + [(i, n) for n in (12, 16) for i in range(127-n)]
    accounts, months, micro = [], [], []
    for s, cost in itertools.product(STRATEGIES, core.CHARGES):
        small, _ = simulate(prices, calendar, plan, s, cost, 0, 126, 8.)
        check(small["cash"] == 8. and small["buys"] == small["sales"] == 0, "minimum")
        micro.append({f: small[f] for f in ("strategy", "cost", "cash", "buys", "sales", "closures", "fees")})
        for i, n in runs:
            r, history = simulate(prices, calendar, plan, s, cost, i, n)
            accounts.append(r)
            if n == 126:
                months.extend(dict(strategy=s, cost=cost, **m) for m in history)
    check(len(signals) == 55 and len(months) == 2268, "selection or month count")
    prior = baseline(accounts, months)
    parts, counts = decide(accounts)
    sheets = dict(Signals=signals, Accounts=accounts, Months=months, Pilot=micro, Splits=parts, Counts=counts)
    hashes = {k + ".csv": save(k + ".csv", v) for k, v in sheets.items()}
    receipt = dict(seal=seal, sha256=hashes, runtime=sys.version.split()[0], tests=tests, baseline=prior,
                   coverage=coverage, unpriced_held=0, performance_sessions=2637, rows={k:len(v) for k,v in sheets.items()},
                   passed_parts=sum(row["pass_both"] for row in parts), retire=not all(row["pass_both"] for row in parts))
    print("Result digest", save("Receipt.json", receipt))


if __name__ == "__main__":
    if sys.argv[1:] == ["test"]:
        print(fixtures())
    elif sys.argv[1:] == ["seal"]:
        check(not (HERE / "Seal.json").exists() and not list(HERE.glob("*.csv")), "already sealed")
        print(save("Seal.json", dict(time=dt.datetime.now(dt.timezone.utc).isoformat(), inputs=manifest())))
    elif len(sys.argv) == 3 and sys.argv[1] == "score":
        check(digest(HERE / "Seal.json") == sys.argv[2] and manifest() == as_json(HERE / "Seal.json")["inputs"],
              "changed frozen input")
        score(sys.argv[2])
    else:
        raise SystemExit("test | seal | score <digest>")
