"""Reconstruct D1 from the locked text using closed-form cohort counts. No imports from the lead."""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil
from pathlib import Path


HERE = Path(__file__).resolve().parent
LOCK = {
    "Protocol.md": "cc1894631c42969cffc4cc727c7906a58d145a514da7025c67630d8cf3b45754",
    "Scoring.md": "67a506c6fc3cd4b804d1e1b136af68f07f4dd6cbc08897b43150a6eb15cd554f",
}
SETUP_HOURS = 12
HOURLY_CENTS = 4000
GOAL_CENTS = 400000
LIMIT = 80
SCENARIOS = ("base", "two_wins", "no_wins", "first_unpaid", "double_work", "delay",
             "combined", "overhead", "no_access")


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


@dataclass(frozen=True)
class Channel:
    name: str
    prices: tuple[int, int, int]
    tries: int
    wins: int
    entry: F
    delivery: int
    seller_share: F

    def received(self, cents):
        return cents * self.seller_share * F(98, 100)

    def fixed_hours(self):
        return 4 + self.tries * self.entry


MANAGED = Channel("managed", (300, 750, 1500), 20, 4, F(1, 2), 6, F(4, 5))
CONTESTS = Channel("contests", (150, 500, 1500), 10, 1, F(3), 2, F(9, 10))
CHANNELS = (MANAGED, CONTESTS)


@dataclass(frozen=True)
class Model:
    route: Channel
    dollars: int
    case: str

    @property
    def params(self):
        r, s = self.route, self.case
        volume = 0 if s == "no_access" else r.tries
        won = {"no_access": 0, "no_wins": 0, "two_wins": 2}.get(s, r.wins)
        bad = int(s in ("combined", "first_unpaid"))
        lag = 1 + int(s in ("combined", "delay"))
        work = 1 + int(s in ("combined", "double_work"))
        per_entry = r.entry * (work if r == CONTESTS else 1)
        per_delivery = r.delivery * work
        overhead = 4000 * int(s == "overhead")
        hours = 4 * int(volume > 0) + per_entry * volume + won * per_delivery
        assert 0 <= bad <= won <= volume <= r.tries and hours.denominator == 1
        return volume, won, bad, lag, per_entry, per_delivery, overhead, int(hours)

    @property
    def key(self):
        return dict(channel=self.route.name, dollars=self.dollars, case=self.case)

    def cutoff(self, m):
        """An end-of-month state. Classification of missed payments uses final model outcomes."""
        assert 0 <= m <= 16
        attempts, won, bad, lag, entry, delivery, fee, h = self.params
        paying = won - bad
        gross = self.dollars * 100
        net = self.route.received(gross)
        assert net.denominator == 1
        net = int(net)
        settled = max(0, m - lag) * paying
        open_units = min(m, lag) * paying
        assert settled + open_units + bad * m == won * m
        total_hours = SETUP_HOURS + m * h
        failed_hours = m * (attempts - won) * entry
        unpaid_hours = m * bad * (entry + delivery)
        paid_hours = m * paying * (entry + delivery)
        admin_hours = m * 4 * int(attempts > 0)
        assert total_hours == SETUP_HOURS + failed_hours + unpaid_hours + paid_hours + admin_hours
        receipts = settled * net
        cash = receipts - m * fee
        return dict(
            attempts=m * attempts, wins=m * won, failed=m * (attempts - won),
            bad_units=m * bad, settled_units=settled, pending_units=open_units,
            lost_cents=m * bad * net, pending_cents=open_units * net,
            gross_won_cents=m * won * gross, gross_settled_cents=settled * gross,
            friction_cents=settled * (gross - net), receipts_cents=receipts, outlay_cents=m * fee,
            owner_cents=cash, hours=total_hours, failed_minutes=int(failed_hours * 60),
            unpaid_minutes=int(unpaid_hours * 60), administration_hours=admin_hours,
            surplus_cents=cash - HOURLY_CENTS * total_hours,
            overloads=m * int(h > LIMIT))

    def span(self, lo, hi):
        """lo=1 includes setup in the period total. Monthly target and loss counts always omit setup."""
        end = self.cutoff(hi)
        start = self.cutoff(lo - 1) if lo > 1 else {k: 0 for k in end}
        period = {k: n - start[k] for k, n in end.items()}
        for k in ("pending_units", "pending_cents"):
            period[k] = end[k]
        states = [self.cutoff(t) for t in range(lo-1, hi+1)]
        cash_before_deposits = [a["owner_cents"] - self.params[6] for a in states[:-1]]
        period["outside_cents"] = max(0, -min(cash_before_deposits))
        for stem in ("surplus", "owner"):
            key = stem + "_cents"
            monthly = [b[key] - a[key] for a, b in zip(states, states[1:])]
            period[stem + "_worst_cents"] = min(monthly)
            period[stem + "_loss_months"] = sum(n < 0 for n in monthly)
            period[stem + "_goal_months"] = sum(n >= GOAL_CENTS for n in monthly)
            period[stem + "_average_pass"] = int(period[key] >= len(monthly) * GOAL_CENTS)
            period[stem + "_average_cents"] = str(F(period[key], len(monthly)))
        return dict(**self.key, first=lo, last=hi, **period)


def reverse(ch, months, collected, setup):
    target = GOAL_CENTS * months
    fixed = int(target + HOURLY_CENTS * (setup + months * ch.fixed_hours()))
    variable = months * HOURLY_CENTS * ch.delivery
    capacity = int((LIMIT - ch.fixed_hours()) // ch.delivery)

    def margin(cents, wins, lost=0):
        return collected * ch.received(cents) * (wins - lost) - wins * variable - fixed

    gross_need = ceil((fixed + variable * ch.wins) / (collected * ch.wins * ch.received(1)))
    assert margin(gross_need-1, ch.wins) < 0 <= margin(gross_need, ch.wins)
    for dollars in ch.prices:
        unit = dollars * 100
        slope = collected * ch.received(unit) - variable
        required = ceil(fixed / slope) if slope > 0 else None
        if required is not None:
            assert margin(unit, required-1) < 0 <= margin(unit, required)
        within_attempts = required is not None and required <= ch.tries
        achievable = within_attempts and required <= capacity
        base = dict(channel=ch.name, months=months, dollars=dollars, base_wins=ch.wins,
                    required_price_cents=gross_need, time_capacity=capacity, attempt_cap=ch.tries,
                    effective_capacity=min(capacity, ch.tries), slope_cents=int(slope),
                    algebraic_wins=required, within_attempts=int(within_attempts), feasible=int(achievable))
        yield dict(**base,
                   selected_wins=required if within_attempts else None,
                   monthly_hours=int(ch.fixed_hours() + required * ch.delivery) if within_attempts else None,
                   surplus_cents=int(target + margin(unit, required)) if within_attempts else None,
                   lose_one_cents=int(target + margin(unit, required, 1)) if within_attempts else None)


def calculations():
    spans = [(1, 12), (13, 16), (1, 16)]
    periods = [Model(ch, d, s).span(lo, hi)
               for ch in CHANNELS for d in ch.prices for s in SCENARIOS for lo, hi in spans]
    prices = [row for ch in CHANNELS for m, paid, setup in [(1, 1, 0), (12, 11, 12)]
              for row in reverse(ch, m, paid, setup)]
    assert len(periods) == 162 and len(prices) == 12
    for a, b, c in zip(periods[::3], periods[1::3], periods[2::3]):
        for k in ["wins", "failed", "bad_units", "settled_units", "hours", "surplus_cents",
                  "owner_cents", "receipts_cents", "failed_minutes", "unpaid_minutes"]:
            assert a[k] + b[k] == c[k]
        assert b["pending_cents"] == c["pending_cents"]
        assert c["gross_won_cents"] == c["wins"] * c["dollars"] * 100
    assert Model(MANAGED, 1500, "base").span(13, 16)["surplus_cents"] == 4 * 318400
    assert Model(CONTESTS, 1500, "base").span(13, 16)["surplus_cents"] == -4 * 11700
    assert Model(MANAGED, 300, "overhead").span(1, 12)["outside_cents"] == 8000
    assert Model(CONTESTS, 1500, "combined").span(1, 16)["receipts_cents"] == 0
    assert Model(MANAGED, 750, "no_access").span(1, 16)["surplus_cents"] == -48000
    return periods, prices


def main():
    for name, expected in LOCK.items():
        assert sha(HERE.parent / name) == expected, "Input changed. Recheck D1 before rebuilding."
    rows, prices = calculations()
    outputs = {}
    for stem, records in (("Periods.csv", rows), ("Hurdles.csv", prices)):
        path = HERE / stem
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
        outputs[stem] = dict(rows=len(records), sha256=sha(path))
    receipt = dict(study="PIP-278 D1 independent construction", input_sha256=LOCK,
                   program_sha256=sha(Path(__file__)), results=outputs)
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
