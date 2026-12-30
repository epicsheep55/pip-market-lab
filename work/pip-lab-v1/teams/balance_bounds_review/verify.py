"""PIP-129. Later-period balance medians, rank bounds and sale counts from released paper ledgers."""
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "run01"
RECEIPT = "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"
PLAN = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
START = 8_000_000
DATES = {"majors": ("2026-02", "2026-08"), "solana": ("2026-06", "2026-12")}
FEES = {"lower": (10, 310), "standard": (20, 3100), "stress": (50, 6200)}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def document(path, expected):
    payload = path.read_bytes()
    check(sha256(payload).hexdigest() == expected, "ledger digest")
    return json.loads(payload, parse_float=Fraction)


def date(s):
    return int(datetime.strptime(s, "%Y-%m").replace(tzinfo=timezone.utc).timestamp())


def dollars(twice_micro):
    """Exactly seven decimal places even where a median is half a microdollar."""
    units, fractional = divmod(abs(twice_micro) * 5, 10_000_000)
    return ("-" if twice_micro < 0 else "") + f"{units}.{fractional:07d}"


def scans():
    info = document(SRC / "receipt.json", RECEIPT)
    pins = {item["worker"]: item["sha"] for item in info["records"]}
    check(info["plan"] == PLAN and len(info["records"]) == 12 and set(pins) == set(range(1, 13)), "arm list")
    values = {key: {} for key in FEES}
    for i, expected in pins.items():
        arm = document(SRC / f"arm-{i:02d}.json", expected)
        check(arm["arm"] == i and arm["plan"] == PLAN and set(arm["books"]) == set(DATES), "arm plan")
        for basket, book in arm["books"].items():
            key = f"{basket}-{i:02d}"
            for case in book["outcomes"]:
                if case["phase"] != "later":
                    continue
                tier = case["scenario"]
                check(tier in values and key not in values[tier] and
                      (case["start"], case["end"]) == DATES[basket] and case["group"] == basket and
                      case["id"] == book["id"] == i and FEES[tier] == (case["bps"], case["fee"]), "projection")
                closed = []
                cash = START
                begin, finish = map(date, DATES[basket])
                previous = begin
                for decision, _, entry, sale, _, ticket, ratio, net, balance in case["trades"]:
                    check(begin <= decision and previous <= entry == decision+3600 < sale < finish, "sale chronology")
                    check(net == ticket * ratio * Fraction(10000-case["bps"], 10000)**2 // 1
                          - ticket - 2*case["fee"], "closed sale arithmetic")
                    cash += net
                    check(cash == balance, "running balance")
                    previous = sale
                    closed.append(net)
                n = len(closed)
                wins = sum(p > 0 for p in closed)
                losses = sum(p < 0 for p in closed)
                check(n == case["n"] > 0 and wins == case["wins"] and n-wins-losses == case["flat"], "counts")
                check(cash == START+case["closed_net"] and cash-max(closed) == START+case["without_best"],
                      "best sale calculation")
                incomplete = case["unresolved"] is not None
                check((case["net"] is None) == incomplete and (incomplete or case["net"] == cash-START),
                      "incomplete status")
                # Missing accounts have no end balance. Do not substitute a settled subtotal.
                values[tier][key] = None if incomplete else dict(
                    rule=book["label"], ending_micro=cash, closes=n, wins=wins, losses=losses,
                    flat=n-wins-losses, best_gain_micro=max(closed), without_best_micro=cash-max(closed))
    identity = {f"{basket}-{i:02d}" for basket in DATES for i in pins}
    check(all(set(cases) == identity for cases in values.values()), "24 scenarios per mode")
    return values, pins


def middle_rank_patterns():
    """Every ordering of 5 unknown and 19 observed balances, without assigning any missing value."""
    possibilities = set()
    count = 0
    for missing in combinations(range(1, 25), 5):
        count += 1
        # Lower/upper known ranks bracketing a missing middle observation.
        # At an observed slot both ranks are the position among known balances.
        bounds = []
        for pos in (12, 13):
            rank = pos - sum(x <= pos for x in missing)
            bounds.append((rank, rank + int(pos in missing)))
        possibilities.add(tuple(bounds))
    check(count == 42504, "all placements")
    return possibilities, count


def summary(cases, patterns):
    ordered = sorted((r["ending_micro"], name) for name, r in cases.items() if r is not None)
    missing = sorted(k for k, r in cases.items() if r is None)
    check((len(ordered), len(missing)) == (19, 5), "missing positions")
    balances = [x for x, _ in ordered]
    low = balances[6] + balances[7]
    high = balances[11] + balances[12]
    check(low == min(sum(balances[left-1] for left, right in pair) for pair in patterns) and
          high == max(sum(balances[right-1] for left, right in pair) for pair in patterns), "median bounds")
    complete = {name: cases[name] for _, name in ordered}
    fractions = {k: Fraction(v["wins"], v["closes"]) for k,v in complete.items()}

    def extrema(target):
        return {key:[v["wins"],v["closes"]] for key,v in complete.items() if fractions[key] == target}

    hundred = [k for k,v in complete.items() if v["closes"] >= 100]
    winners = [k for k,v in complete.items() if v["ending_micro"] > START]
    positive_without_best = [k for k in winners if complete[k]["without_best_micro"] > START]
    return dict(completed=len(ordered), missing=missing, complete_by_balance=complete,
                median_complete_usd=dollars(2*balances[9]), median_all_24_usd_bounds=[dollars(low), dollars(high)],
                median_rank_sources={str(i):ordered[i-1][1] for i in (7, 8, 10, 12, 13)},
                profitable=winners, profitable_without_best=positive_without_best,
                at_least_100_closes=hundred, at_least_100_and_beat_cash=[k for k in hundred if k in winners],
                wins_and_losses=sum(v["wins"] > 0 and v["losses"] > 0 for v in complete.values()),
                fewest_wins_as_fraction=extrema(min(fractions.values())),
                most_wins_as_fraction=extrema(max(fractions.values())))


def run():
    values, pins = scans()
    patterns, placements = middle_rank_patterns()
    return dict(receipt_sha256=RECEIPT, plan_reference=PLAN, arms_sha256=pins,
                code_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                period_start_and_exclusive_end=DATES, starting_micro=START,
                all_24_middle_ranks=[12,13], lower_known_ranks=[7,8], upper_known_ranks=[12,13],
                missing_position_sets_checked=placements, modes={k:summary(v, patterns) for k,v in values.items()},
                scope="Historical simulations only. Each cost setting shares selections. Missing balances remain unknown.")


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=True, indent=2))
