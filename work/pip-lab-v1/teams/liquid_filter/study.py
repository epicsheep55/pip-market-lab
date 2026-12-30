"""PIP-142. Offline, read-only to the frozen R1 research inputs. Python 3.12."""
from collections import Counter
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLAN = "a4c8b72f6262065573887816415936b88a8c00933dfe2db7e19e202bd4ca1961"
PROTOCOL = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
RECEIPT = "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"
ARM = "af0d6ef2fb3b44708ea1e460f6bfd00bd37c042aa7efbd71dae4703ade9990c4"
PERIODS = {"majors": ("2025-08", "2026-02", "2026-08"),
           "solana": ("2025-12", "2026-06", "2026-12")}
START = 8_000_000
COSTS = {"standard": (20, 3100), "stress": (50, 6200)}
BAR = struct.Struct("<7d")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def checked(path, digest):
    require(path.resolve() == path and path.is_file() and 0 < path.stat().st_size <= 9_000_000, path.name)
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, "binding changed " + path.name)
    return data


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def midnight(month):
    return int(datetime.fromisoformat(month + "-01").replace(tzinfo=timezone.utc).timestamp())


def history():
    checked(HERE / "Plan.md", PLAN)
    proto = json.loads(checked(ROOT / "protocol.json", PROTOCOL))["data"]
    receipt = json.loads(checked(ROOT / "run01/receipt.json", RECEIPT))
    arm = json.loads(checked(ROOT / "run01/arm-06.json", ARM))
    require(arm["arm"] == 6 and arm["plan"] == receipt["plan"] == PROTOCOL, "ledger plan")
    require([item["sha"] for item in receipt["records"] if item["worker"] == 6] == [ARM], "worker")
    require(proto["arms"][5] == "Unusual activity" and proto["hours"][5] == 12, "rule")
    require(proto["scenarios"][:2] == [[key, *pair] for key, pair in COSTS.items()], "costs")
    for name, periods in PERIODS.items():
        require(tuple(proto["periods"][name][1:]) == periods, "dates")
        book = arm["books"][name]
        require((book["label"], book["duration"], book["id"]) == (proto["arms"][5], 12, 6), "book")
    return proto["sources"], arm["books"]


def rule_pick(features):
    eligible = tuple(j for j, v in enumerate(features) if v is not None)
    if len(eligible) < 4:
        return None, eligible
    choices = [(-features[j][6], j) for j in eligible
               if features[j][6] >= 2.0 and 0.005 < features[j][1] < 0.10]
    return (min(choices)[1] if choices else None), eligible


class Prices:
    def __init__(self, group, sources):
        base = ROOT / "inputs" / group
        meta = json.loads(checked(base.with_suffix(".json"), sources["json"]))
        self.names = tuple(meta["symbols"])
        self.sol = self.names.index("SOLUSDT" if group == "majors" else "SOLUSDC")
        self.start, self.hours = meta["start"], meta["hours"]
        self.data = checked(base.with_suffix(".bin"), sources["bin"])
        require(meta["group"] == group and meta["sha"] == sources["bin"], "source digest")
        require(self.start % 86400 == 0 and meta["end"] == self.start + 3600 * self.hours, "clock origin")
        require(tuple(sorted(set(self.names))) == self.names and len(self.names) == 7, "names")
        require(meta["bar"] == "open high low close quote count takerQuote" and
                len(self.data) == 7 * self.hours * BAR.size, "bar layout")
        source = checked(base.with_suffix(".jsonl"), sources["jsonl"])
        self.decisions = {}
        for z, line in enumerate(source.splitlines()):
            i, _, features = json.loads(line)
            require(i == 168 + z * 6 and i < self.hours and len(features) == 7, "reviews")
            self.decisions[i] = rule_pick(features)
        require(len(self.decisions) == len(range(168, self.hours, 6)), "truncated reviews")

    def stamp(self, i):
        return self.start + i * 3600

    def bar(self, j, i):
        require(0 <= j < 7 and 0 <= i < self.hours, "price outside sealed tape")
        return BAR.unpack_from(self.data, BAR.size * (self.hours * j + i))


def valid(bar):
    o, h, low, close, volume, count, taker = bar
    return (all(map(math.isfinite, bar)) and 0 < low <= min(o, close) <= max(o, close) <= h
            and volume > 0 and count > 0 and count.is_integer() and 0 <= taker <= volume)


def prior_days(prices, j, i, count):
    end = i - i % 24
    start = end - count * 24
    if start < 0:
        return None
    out = []
    for first in range(start, end, 24):
        block = [prices.bar(j, h) for h in range(first, first + 24)]
        if not all(valid(x) for x in block):
            return None
        out.append((block[-1][3], math.fsum(x[4] for x in block)))
    return out


def measure(days):
    require(len(days) == 15, "14 return days")
    return math.fsum(abs(days[d][0] / days[d - 1][0] - 1) / days[d][1] for d in range(1, 15)) / 14


def classify(prices, j, i, eligible):
    n = len(eligible)
    require(4 <= n <= 7 and j in eligible, "illiquidity denominator")
    limit = max(1, 3 * n // 10)
    scores = {}
    for k in eligible:
        d = prior_days(prices, k, i, 15)
        scores[prices.names[k]] = None if d is None else measure(d)
    missing = sorted(k for k, v in scores.items() if v is None)
    order = [] if missing else sorted(scores, key=lambda key: (scores[key], key))
    rank = None if missing else order.index(prices.names[j]) + 1
    return dict(eligible=n, cap=limit, scores=scores, missing=missing, rank=rank,
                keep=None if rank is None else rank <= limit)


def state(prices, i):
    d = prior_days(prices, prices.sol, i, 31)
    if d is None:
        return "unknown"
    a, b = d[0][0], d[-1][0]
    return "rising" if b > a else "falling" if b < a else "flat"


def cost(stake, ratio, scenario):
    bp, fixed = COSTS[scenario]
    return math.floor(stake * ((10000 - bp) / 10000)**2 * ratio) - stake - 2 * fixed


def fits(stake, cash, scenario):
    return (420000 <= stake <= 620000 and stake % 10000 == 0
            and stake + 2 * COSTS[scenario][1] <= min(820000, cash // 10))


def position(cash, scenario):
    stake = min(620000, ((min(820000, cash // 10) - 2 * COSTS[scenario][1]) // 10000) * 10000)
    return stake if stake >= 420000 else 0


def settle(prices, j, i):
    start, end = i + 1, i + 13
    entry = prices.bar(j, start)[0]
    if not entry > 0:
        return "no_entry", start, None
    for h in range(start, end):
        o, _, low, *_ = prices.bar(j, h)
        if not o > 0:
            return "unpriced", h, None
        if low <= 0.85 * entry:
            return "stop", h, min(0.85, o / entry)
    sale = prices.bar(j, end)[0]
    if not sale > 0:
        return "unpriced", end, None
    return "time", end, sale / entry


def source_replay(prices, original, start, end, scenario):
    """Reconstruct every R1 attempt including rows absent from the closed-sales ledger."""
    require((original["bps"], original["fee"]) == COSTS[scenario], "ledger fee")
    audit, attempts = Counter(), []
    equity, busy, count, unresolved = START, -1, 0, None
    for i in range(start, end, 6):
        audit["reviews"] += 1
        j, eligible = prices.decisions[i]
        if j is None:
            continue
        audit["signals"] += 1
        if i <= busy:
            audit["overlap"] += 1
            continue
        if i + 13 >= end:
            audit["window_end"] += 1
            continue
        stake = position(equity, scenario)
        if not stake:
            audit["too_small"] += 1
            continue
        require(fits(stake, equity, scenario), "source budget")
        why, k, ratio = settle(prices, j, i)
        audit[why] += 1
        token = prices.names[j]
        key = [prices.stamp(i), token, prices.stamp(i + 1), prices.stamp(k), why, stake,
               None if ratio is None else round(ratio, 12)]
        item = dict(i=i, j=j, eligible=eligible, key=key, pnl=None, gross=None)
        attempts.append(item)
        if why == "no_entry":
            continue
        if why == "unpriced":
            unresolved = dict(decision=key[0], asset=token, entry=key[2], unknown=key[3], size=stake)
            break
        amount = cost(stake, ratio, scenario)
        equity += amount
        row = original["trades"][count]
        require(row == [*key, amount, equity], f"ledger difference {scenario} {count}")
        item["pnl"] = row[7]
        item["gross"] = math.floor(stake * row[6]) - stake
        busy, count = k, count + 1
    require(dict(audit) == original["audit"] and unresolved == original["unresolved"], "audit totals")
    require(count == original["n"] == len(original["trades"]), "closed count")
    require(equity - START == original["closed_net"] and
            original["net"] == (None if unresolved else equity - START), "source cash balance")
    return attempts


def sol_hold(prices, a, b, scenario, original):
    a += 1
    b -= 1
    p, q = prices.bar(prices.sol, a)[0], prices.bar(prices.sol, b)[0]
    gain = cost(620000, q / p, scenario) if min(p, q) > 0 else None
    require(gain == original["hold_sol"], "SOL endpoint benchmark")
    invalid = [utc(prices.stamp(i)) for i in range(a, b + 1) if not valid(prices.bar(prices.sol, i))]
    return {"endpoint_net": gain, "net": None if invalid else gain, "invalid_hours": invalid}


def pair_ledgers(standard, stress):
    other = {event["key"][0]: event for event in stress}
    require(len(other) == len(stress), "stress time must be unique")
    matched, mismatched = [], []
    for row in standard:
        event = other.pop(row["key"][0], None)
        if not event or event["key"] != row["key"]:
            mismatched.append({"standard": row["key"], "stress": event["key"] if event else None})
            matched.append(None)
        else:
            matched.append(event["pnl"])
    mismatched.extend({"standard": None, "stress": x["key"]} for x in other.values())
    return matched, mismatched


def rows_for(prices, group, phase, attempts, matches):
    rows = []
    for seq, (attempt, stress) in enumerate(zip(attempts, matches, strict=True), 1):
        i = attempt["i"]
        decision, token, entry, exit_time, reason, stake, ratio = attempt["key"]
        before = prices.stamp(i - i % 24)
        rank = classify(prices, attempt["j"], i, attempt["eligible"])
        rows.append(dict(group=group, phase=phase, attempt=seq, decision=utc(decision), symbol=token,
                         begin_utc=utc(before - 15 * 86400), end_exclusive_utc=utc(before),
                         **rank, every_third=seq % 3 == 0, regime=state(prices, i),
                         entry=utc(entry), exit_or_check=utc(exit_time), why=reason, stake=stake,
                         exposure_hours=(exit_time - entry) // 3600 if ratio is not None else None,
                         display_ratio=ratio, gross=attempt["gross"], standard=attempt["pnl"], stress=stress))
    return rows


def path_summary(rows, strategy, scenario, mismatches):
    net = draw = peak = gross = filled = wins = hours = fixed = 0
    peak, equity = START, START
    accepted, refused, no_entry = 0, 0, 0
    issues, amounts, assets = [], [], Counter()
    states = {key: {"closed": 0, "net": 0} for key in ("falling", "flat", "rising", "unknown")}
    if scenario == "stress" and mismatches:
        issues.append("stress_mismatch")
    for item in rows:
        seq = item["attempt"]
        choice = {"original": True, "third": item["every_third"], "filtered": item["keep"]}[strategy]
        if choice is None:
            issues.append(f"rank_unavailable/{seq}")
            continue
        if not choice:
            refused += 1
            continue
        accepted += 1
        if not fits(item["stake"], equity, scenario):
            issues.append(f"budget/{seq}")
            break
        if item["why"] == "no_entry":
            no_entry += 1
            continue
        amount = item[scenario]
        if item["why"] == "unpriced" or amount is None:
            issues.append(f"unresolved_or_unmatched/{seq}")
            break
        amounts.append(amount)
        net += amount
        gross += item["gross"]
        fixed += 2 * COSTS[scenario][1]
        equity += amount
        peak = max(peak, equity)
        draw = max(draw, peak - equity)
        assets[item["symbol"]] += amount
        states[item["regime"]]["closed"] += 1
        states[item["regime"]]["net"] += amount
        filled += 1
        wins += int(amount > 0)
        hours += item["exposure_hours"]
    require(sum(assets.values()) == net == equity - START == sum(s["net"] for s in states.values()), "P&L total")
    require(sum(s["closed"] for s in states.values()) == filled, "regime coverage")
    leader = min(assets, key=lambda k: (-assets[k], k)) if assets else None
    return dict(attempts=accepted, voluntary_skips=refused, no_entry=no_entry, closed=filled, wins=wins,
                exposure_hours=hours, gross=gross, cost=gross - net, fixed=fixed,
                percentage_and_rounding=gross - net - fixed, closed_net=net,
                net=None if issues else net, final_cash=None if issues else equity, drawdown=draw,
                best_trade=max(amounts, default=None), without_best=net - max(amounts) if len(amounts) > 1 else None,
                top_asset=leader, without_top_asset=net - assets[leader] if leader else None,
                by_asset=dict(assets), by_regime=states, issues=issues)


def check_controls(book, summary):
    for old, new in (("n", "closed"), ("wins", "wins"), ("closed_net", "closed_net"),
                     ("net", "net"), ("cost_total", "cost"), ("draw", "drawdown"),
                     ("without_best", "without_best")):
        require(book[old] == summary[new], f"ledger metric {old}")


def gates(report):
    standard, stress = report["standard"], report["stress"]
    candidate = standard["filtered"]
    result = candidate["net"]
    controls = {"cash": 0, "original": standard["original"]["net"],
                "third": standard["third"]["net"], "sol": standard["sol"]["net"]}
    both = (standard, stress)
    decisions = {
        "at_least_100": candidate["closed"] >= 100,
        "ranks_complete": not report["rank_unknown"],
        "stress_matched": not report["mismatches"],
        "comparable_paths": all(data["sol"]["net"] is not None and
                                all(data[arm]["net"] is not None for arm in ("original", "third", "filtered"))
                                for data in both),
        "stress_positive": stress["filtered"]["net"] is not None and stress["filtered"]["net"] > 0,
        "without_best_positive": result is not None and candidate["without_best"] is not None
                                 and candidate["without_best"] > 0,
    }
    for label, value in controls.items():
        decisions["beats_" + label] = (result is not None and value is not None and result > value)
    return decisions


def evaluate(prices, book, group, phase, left, right):
    a, b = ((midnight(m) - prices.start) // 3600 for m in (left, right))
    require(a >= 31 * 24 and a % 24 == b % 24 == 0 and a < b <= prices.hours, "bounds")
    rec = {r["scenario"]: r for r in book["outcomes"] if r["phase"] == phase and r["scenario"] in COSTS}
    sources = {}
    for scenario, item in rec.items():
        require(item["group"] == group and item["id"] == 6 and
                (item["start"], item["end"]) == (left, right), "source window")
        sources[scenario] = source_replay(prices, item, a, b, scenario)
    matches, mismatches = pair_ledgers(sources["standard"], sources["stress"])
    rows = rows_for(prices, group, phase, sources["standard"], matches)
    out = dict(group=group, phase=phase, start=left, end_exclusive=right, opportunity_count=len(rows),
               original_audit={k: r["audit"] for k, r in rec.items()},
               rank_unknown=[r["attempt"] for r in rows if r["keep"] is None],
               mismatches=mismatches, counts_by_rank=dict(Counter(str(r["rank"]) for r in rows)),
               counts_by_eligible=dict(Counter(str(r["eligible"]) for r in rows)))
    for scenario in COSTS:
        data = {arm: path_summary(rows, arm, scenario, mismatches) for arm in ("original", "filtered", "third")}
        if scenario == "standard" or not mismatches:
            check_controls(rec[scenario], data["original"])
        data["sol"] = sol_hold(prices, a, b, scenario, rec[scenario])
        data["cash"] = {"net": 0, "final_cash": START}
        out[scenario] = data
    out["gates"] = gates(out)
    out["failed"] = [k for k, v in out["gates"].items() if not v]
    return out, rows


def tables():
    sources, books = history()
    results, rows = [], []
    for group, bounds in PERIODS.items():
        prices = Prices(group, sources[group])
        for phase, left, right in zip(("validation", "later"), bounds[:2], bounds[1:], strict=True):
            out, items = evaluate(prices, books[group], group, phase, left, right)
            results.append(out)
            rows.extend(items)
        del prices
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=tuple(rows[0]), lineterminator="\n")
    writer.writeheader()
    for item in rows:
        writer.writerow(dict(item, scores=json.dumps(item["scores"], sort_keys=True, allow_nan=False),
                             missing="|".join(item["missing"])))
    attempts = stream.getvalue().encode("ascii")
    pass_groups = [g for g in PERIODS if all(not r["failed"] for r in results if r["group"] == g)]
    summary = dict(study="PIP-142", scope="familiar run01. No live permission.", plan=PLAN,
                   script=sha256(Path(__file__).read_bytes()).hexdigest(), protocol=PROTOCOL,
                   ledger=ARM, receipt=RECEIPT, input_digests=sources, cost_cases=COSTS,
                   money="integer microdollars", interval="UTC [start, end)", attempts=len(rows),
                   attempts_sha256=sha256(attempts).hexdigest(), windows=results, pass_baskets=pass_groups)
    report = (json.dumps(summary, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")
    return {"Attempts.csv": attempts, "Results.json": report}


def main():
    require(sys.argv[1:] in ([], ["--record"]), "use --record once or no arguments to verify")
    data = tables()
    for name, raw in data.items():
        out = HERE / name
        if sys.argv[1:]:
            with out.open("xb") as f:
                f.write(raw)
        require(out.read_bytes() == raw, "output differs " + name)
        print("verified", name, sha256(raw).hexdigest())
    for x in json.loads(data["Results.json"])["windows"]:
        print(x["group"], x["phase"], x["standard"]["filtered"]["closed"],
              x["standard"]["filtered"]["net"], x["stress"]["filtered"]["net"], x["failed"])


if __name__ == "__main__":
    main()
