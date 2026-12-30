"""Run the fixed PIP-19 grid and controlled accounting challenges. No connectivity."""
import argparse
import csv
from io import StringIO
import json

from funds import (Book, COSTS, ROOT, STARTS, SYNTHETIC, U, WEEK, basis, growth, offer,
                   lowest_ticket, lowest_receipt, require, reserve)
from history import grid


def thresholds():
    rows = []
    for label, setting in COSTS.items():
        ticket = lowest_ticket(SYNTHETIC, setting)
        for start in STARTS:
            for policy in ("cash", "limited"):
                h = start*U
                b = Book(h, policy, -1)
                rows.append(dict(scenario=label, start=h, policy=policy, locked=b.locked,
                                 old_growth=h-b.opening, operating=b.operating,
                                 surviving=b.opening, permanent=b.frozen,
                                 permitted_debit=b.market_budget(True),
                                 relaxed_investable=b.market_budget(False) >= ticket,
                                 minimum_seed=ticket, fresh_needed=ticket*2,
                                 net_receipt_needed=lowest_receipt(h, policy, 2*ticket),
                                 full_seed_fresh_needed=16*U,
                                 full_seed_receipt=lowest_receipt(h, policy, 16*U)))
    return rows


def proof(t):
    return [(t-(4-j)*WEEK, value) for j,value in enumerate((U, U, -U, U))]


def challenges():
    s = COSTS["base"]
    when = 5*WEEK
    b = Book(1_000*U, "limited", -1)
    events = []
    def note(step, t):
        prediction = b.decision(t, proof(t), SYNTHETIC, s, False)
        events.append(dict(step=step, cleared=b.cleared, locked=b.locked,
                           spent=b.growth_lost, withdrawn=b.withdrawn, committed=b.committed,
                           free=b.free, current_gain=b.current, eligible=b.eligible,
                           allowed=prediction.amount, reason=prediction.reason))
    note("No income", when)
    b.settle(16*U)
    note("Earn 16 net", when)
    b.withdraw(4*U)
    note("Withdraw 4", when)
    b.settle(4*U)
    note("Earn 4 net", when)
    b.commit(when, proof(when), SYNTHETIC, s, False)
    note("Reserve first seed", when)
    b.refail(when+1)
    when += 6*WEEK
    note("Lose first seed and requalify", when)
    b.settle(-4*U)
    note("Lose 4", when)
    b.settle(17*U)
    note("Earn 17 net", when)
    b.commit(when, proof(when), SYNTHETIC, s, False)
    note("Reserve second seed", when)
    b.refail(when+1)
    note("Lose second seed and requalify", when+6*WEEK)
    require(b.eligible == 0 and b.growth_lost == 14_500_000, "stale or duplicated credit")
    lock = Book(100*U, "limited", -1)
    original = lock.locked
    lock.settle(32*U)
    prior_lock = lock.locked
    before = lock.free
    lock.withdraw(4*U)
    require(prior_lock == lock.locked and original < lock.locked, "lock reversed")
    shocks = []
    for start in (100, 1_000):
        c = Book(start*U, "limited", -1)
        lot = offer("X", 0, SYNTHETIC, c.market_budget(False), s)
        c.open(lot.debit, False)
        gross = lot.gross(SYNTHETIC//2)
        indicative = lot.mark(SYNTHETIC//2, s)
        c.mark(c.cash+indicative)
        settled = gross >= 5*U
        if settled:
            c.settle(indicative-lot.debit)
        shocks.append(dict(start=start*U, gross=gross, marked=indicative,
                           proceeds=indicative if settled else None, protected=c.locked,
                           open_debit=c.on_market, cash=c.cash, eligible=c.eligible))
    return dict(synthetic_only=True, three_losses=events, price_halving=shocks,
                ratchet=dict(start=100*U, operating=lock.operating, initial_locked=original,
                             hypothetical_net=32*U, new_floor=prior_lock, free_before=before,
                             withdrawn=4*U, free_after=lock.free, locked_after=lock.locked))


def table(items, counters=()):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=items[0].keys(), lineterminator="\n")
    writer.writeheader()
    for row in items:
        writer.writerow({k: f"{v/U:.6f}" if type(v) is int and k not in counters else v
                         for k, v in row.items()})
    return out.getvalue().encode()


def compute():
    data = grid()
    data["thresholds"] = thresholds()
    data["synthetic"] = challenges()
    summary = []
    for row in data["rows"]:
        choice = row["restart"] or {}
        summary.append({k: row[k] for k in ("start", "window", "scenario", "policy", "cap",
                       "opening", "original_operating", "locked", "frozen", "sales", "paid_fees",
                       "net_income", "max_credit", "outstanding", "end_mark")} |
                       dict(reserved=choice.get("amount", 0), correct_limit=choice.get("true_limit"),
                            principal_raided=choice.get("principal_taken", 0), time=choice.get("time")))
    return {"proof.json": (json.dumps(data, allow_nan=False, sort_keys=True,
                             separators=(",", ":"))+"\n").encode(),
            "thresholds.csv": table(data["thresholds"]),
            "history.csv": table(summary, ("sales",)),
            "sequential.csv": table(data["synthetic"]["three_losses"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    check = parser.parse_args().check
    for name, contents in compute().items():
        path = ROOT/name
        if check:
            require(path.read_bytes() == contents, name+" failed reproduction")
        else:
            path.write_bytes(contents)
        print("PASS", name, len(contents))

