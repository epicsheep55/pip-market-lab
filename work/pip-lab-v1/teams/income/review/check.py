"""PIP-19 independent arithmetic. No imports from the simulator or market data."""
from decimal import Decimal as D, ROUND_FLOOR, ROUND_CEILING
from pathlib import Path
from datetime import datetime, UTC
from array import array
from fractions import Fraction
from hashlib import sha256
from collections import Counter
from zipfile import ZipFile
import argparse
import json

M = 1_000_000
F = D("0.002")
MIN = 5*M
ROOT = Path(__file__).resolve().parent


def down(x):
    return int(D(x).to_integral_value(rounding=ROUND_FLOOR))


def up(x):
    return int(D(x).to_integral_value(rounding=ROUND_CEILING))


def reserve(h):
    return h-down(D(h*8*M).sqrt())


def usable(start, basis, income):
    """Preserve the basis as well as the permanent ratchet, after costs."""
    cleared = reserve(start)+basis+income
    return max(0, cleared-reserve(max(start, cleared))-basis)


def required(start, basis, free):
    # Solve directly below and above the previous high. Confirm one tick below.
    initial = reserve(start) + basis
    if initial + free <= start:
        result = free
    else:
        result = up(D(free+basis)**2/(8*M)) - initial
    assert usable(start, basis, result) >= free
    assert usable(start, basis, result-1) < free
    return result


def gap(budget):
    # At $100 per unit, each 10^-8 unit tick costs exactly one microdollar.
    quantity = down(D(budget)/(1+F))
    debit = quantity + up(quantity*F)
    assert debit <= budget
    if down(quantity*D("0.85")) < MIN:
        return None
    gross = quantity // 2
    return dict(gross=gross, residual_cash=budget-debit,
                net=gross-up(gross*F) if gross >= MIN else None)


def calculate():
    if not __debug__:
        raise RuntimeError("Run without optimization")
    qty = up(MIN/D("0.85"))
    assert down(qty*D("0.85")) >= MIN > down((qty-1)*D("0.85"))
    cost = up(qty*F)
    ticket = qty + cost
    assert ticket == 5_894_118 and gap(ticket) is not None and gap(ticket-1) is None
    minimum = ticket*2
    rows = []
    for dollars in [8, 16, 100, 1_000]:
        h = dollars*M
        floor = reserve(h)
        growth = h-floor
        for quarter in (False, True):
            basis = min(growth//4, growth-8*M) if quarter else 0
            remaining = floor+basis
            permanent = remaining*10 <= 7*h
            gate = min(820_000, remaining//10, basis)
            tradable = not permanent and basis >= ticket
            result = dict(start=h, quarter=quarter, reserve=floor, prior_growth=growth-basis,
                          market_basis=basis, remaining=remaining, permanent=permanent,
                          headroom=remaining-up(D(h)*D("0.70")),
                          minimum_net_receipt_ignoring_halts=required(h,basis,minimum),
                          full_seed_receipt_ignoring_halts=required(h,basis,16*M),
                          paper_can_trade=tradable, capped_budget=gate,
                          strict_can_trade=tradable and gate >= ticket,
                          market_gap=gap(basis) if tradable else None)
            if tradable:
                assert result["minimum_net_receipt_ignoring_halts"] == minimum
            rows.append(result)
    assert sum(r["paper_can_trade"] for r in rows) == 2
    assert not any(r["strict_can_trade"] for r in rows)
    assert [r["market_gap"]["net"] is None for r in rows if r["paper_can_trade"]] == [True,False]
    # Modelled at the $1,000 high with sufficient pre-existing risk capital. No
    # new portfolio high here. Age, recovered losses and free cash all constrain.
    checks = []
    for case, old, new, old_deficit, withdrawn, expected in (
        ("stale profits", 12*M, 2*M, 0, 0, M),
        ("prior deficit", 0, 16*M, 7*M, 0, 4_500_000),
        ("income withdrawn", 0, 20*M, 0, 9*M, 5_500_000),
        ("first failure", 0, 16*M, 0, 0, 8*M),
        ("second failure", 8*M, 4*M, 0, 0, 2*M),
        ("one tick short", 0, minimum-1, 0, 0, ticket-1),
        ("boundary", 0, minimum, 0, 0, ticket)):
        # Conservative interpretation of withdrawals as consuming earnings.
        cleared = max(0,new-old_deficit-withdrawn)
        seed = min(8*M,cleared//2)
        assert seed == expected
        naive = min(8*M,(old+new)//2)
        checks.append(dict(test=case, old=old, new_net=new, unrepaired=old_deficit,
                           withdrawals=withdrawn, naive_seed=naive, allowed_seed=seed,
                           clears_minimum=seed >= ticket))
    assert checks[0]["naive_seed"] >= ticket and not checks[0]["clears_minimum"]
    assert checks[4]["naive_seed"] >= ticket and not checks[4]["clears_minimum"]
    return dict(units="microdollars except for quantity ticks of 0.00000001 at $100",
                quantity_ticks=qty, opening_fee=cost, minimum_ticket=ticket,
                minimum_free_profit=minimum, full_seed_free_profit=16*M,
                profiles=rows, challenges=checks)


ORIGIN = datetime(2024, 7, 1, tzinfo=UTC)
UNIT = 10**10
ETH = "ETHUSDT"


def hour(iso):
    return int((datetime.fromisoformat(iso).replace(tzinfo=UTC)-ORIGIN).total_seconds()//3600)


def prices(doc):
    """Read opens and closes again, directly from the pinned ZIPs."""
    manifest = ROOT.parent/doc["archive"]
    meta = json.loads(manifest.read_bytes())
    archives = manifest.parent/meta["archive_relative_to_manifest"]
    op, cl = {}, {}
    for name, fingerprint in sorted(meta["sha256"].items()):
        path = archives/name
        symbol = name.split("-")[0]
        if symbol not in op:
            op[symbol], cl[symbol] = array("Q"), array("Q")
        assert sha256(path.read_bytes()).hexdigest() == fingerprint
        with ZipFile(path) as z:
            with z.open(path.stem+".csv") as stream:
                for line in stream:
                    cols = line.decode("ascii").split(",")
                    assert int(cols[0][:10]) == int(ORIGIN.timestamp()) + 3600*len(op[symbol])
                    op[symbol].append(int(D(cols[1])*10**8))
                    cl[symbol].append(int(D(cols[4])*10**8))
    assert len(op) == 6 and all(len(v)==18264 for v in op.values())
    return op, cl


def count_fee(gross, bps, flat):
    return flat + (gross*bps+9999)//10000


def purchase(price, budget, costs):
    bps, flat = costs
    base = down(D(max(0, budget-flat))*10000/(10000+bps))
    qty = base*UNIT//price
    if qty < up(D(100*MIN*UNIT)/(85*price)):
        return None
    cost = up(D(qty*price)/UNIT)
    fee = count_fee(cost, *costs)
    assert cost+fee <= budget
    return (qty, cost+fee, fee)


def clock(op, cl, begin, finish, costs):
    """Rebuild prior complete weeks before deciding whether to admit a seed."""
    returns = []
    records = []
    for t in range((-(-begin//168))*168, finish-121, 168):
        change = {k:Fraction(cl[k][t-1],cl[k][t-169]) for k in sorted(cl) if k!=ETH}
        key = max(change,key=change.get)
        key = key if change[key] > 1 else None
        prior = returns[-4:]
        assert all(start > begin-1 and start+168 <= t for start,_ in prior)
        scores = [n for i,n in prior]
        passed = (key is not None and len(prior)==4 and None not in scores and
                  sum(scores)>0 and sum(n>0 for n in scores)>=3)
        records.append((t+1,key,cl[ETH][t-1]>cl[ETH][t-673],passed,prior))
        score = 0
        if key:
            entry = t+1
            px = op[key][entry]
            q,debit,_ = purchase(px,8*M,costs)
            due = min([entry+120]+[j+2 for j in range(entry,entry+120)
                                   if cl[key][j]*100<=px*85])
            gross = q*op[key][due]//UNIT
            score = gross-count_fee(gross,*costs)-debit if gross>=MIN else None
        returns.append([t,score])
    return records


def walk(row, events, dates, op, cl, costs):
    h = row["start"]
    base = 0 if row["policy"]=="cash" else min((h-reserve(h))//4,h-reserve(h)-8*M)
    initial = reserve(h)+base
    balance = initial
    strict = row["cap"] == "unchanged"
    stale = row["policy"] == "invalid_stale"
    assert base == row["original_operating"] and initial == row["opening"]
    highest, drawdown = h, 1-initial/h
    frozen = initial*10 <= h*7
    assert row["frozen"] == frozen
    fees = count = seed = max_earned = max_at_proof = gates = overlap = funded = 0
    credit = 0
    due = -1
    for entry, symbol, eth_up, passed, prior in dates:
        if frozen:
            break
        assert due < entry
        assert balance >= reserve(h)
        earned = balance - initial
        free = max(0,balance-reserve(h)-base)
        credit = max(0,min(free,earned))
        max_earned = max(credit,max_earned)
        if not strict and symbol and purchase(op[symbol][entry],min(8*M,credit//2),costs):
            funded += 1
        if passed and not strict:
            gates += 1
            max_at_proof = max(max_at_proof,credit)
            allowed = min(8*M,credit//2)
            raw = min(8*M,max(0,min(16*M,base)+earned)//2,
                      balance-reserve(h)) if stale else allowed
            if purchase(op[symbol][entry],allowed,costs):
                overlap += 1
            if purchase(op[symbol][entry],raw,costs):
                actual = row["restart"]
                assert actual and hour(actual["time"]) == entry
                assert actual["market"] == symbol and actual["shadow"] == prior
                assert actual["amount"] == raw and actual["true_limit"] == allowed
                assert actual["eligible"] == credit
                assert stale and raw>allowed and credit==0 and not actual["correct_feasible"]
                assert raw == actual["principal_taken"] and actual["observed_surplus"] == 0
                seed = raw
                break
        if not eth_up or strict:
            continue
        px = op[ETH][entry]
        ticket = purchase(px,min(base,balance-reserve(h)),costs)
        if not ticket:
            continue
        units,debit,buyfee = ticket
        cash = balance-debit
        assert cash >= reserve(h) and debit <= base
        due = min([entry+120]+[j+2 for j in range(entry,entry+120)
                               if cl[ETH][j]*100<=px*85])
        gross = units*op[ETH][due]//UNIT
        assert gross >= MIN
        for mark in [px,*cl[ETH][entry:due],op[ETH][due]]:
            value = units*mark//UNIT
            nav = cash+value-count_fee(value,*costs)
            highest = max(highest,nav)
            drawdown = max(drawdown,1-nav/highest)
            assert nav >= reserve(h) and nav*10 > highest*7
        sellfee = count_fee(gross,*costs)
        fees += buyfee + sellfee
        pnl = gross-debit-sellfee
        balance += pnl
        h = max(h,balance)
        credit = max(0,balance-reserve(h)-base)
        assert events[count] == [entry,due,debit,units,gross,pnl,balance,reserve(h),credit]
        count += 1
    assert bool(seed) == bool(row["restart"])
    assert count == len(events) == row["sales"] and row["paid_fees"] == fees
    assert balance-seed == row["final_cash"] >= reserve(h)
    assert row["committed"] == seed and row["net_income"] == balance - initial
    assert row["end_mark"] == balance and row["locked"] == reserve(h)
    assert row["peak"] == highest and row["settled_high"] == h
    assert row["marked_drawdown_pct"] == round(drawdown*100,6)
    assert row["max_credit"] == max(max_earned,credit)
    assert not row["outstanding"] and row["denied_sale_hours"]==0
    return gates, max_at_proof, overlap, funded


def audit():
    doc = json.loads((ROOT.parent/"proof.json").read_bytes())
    for path,digest in doc["source_sha256"].items():
        assert sha256((ROOT.parent/path).read_bytes()).hexdigest()==digest,path
    op,cl = prices(doc)
    costs = {"base":(20,0),"high":(50,0),"fixed":(20,50000)}
    thresholds = doc["thresholds"]
    assert len(thresholds)==24
    for r in thresholds:
        h = r["start"]
        b = 0 if r["policy"]=="cash" else min((h-reserve(h))//4,h-reserve(h)-8*M)
        fresh = 2*(5_882_353+count_fee(5_882_353,*costs[r["scenario"]]))
        assert r["fresh_needed"]==fresh and r["operating"]==b
        assert r["net_receipt_needed"] == required(h,b,fresh)
        assert r["full_seed_receipt"] == required(h,b,16*M)
    schedule = {(window,c):clock(op,cl,hour(lo),hour(hi),values)
                for window,(lo,hi) in doc["periods"].items() for c,values in costs.items()}
    assert len({r["id"] for r in doc["rows"]}) == len(doc["rows"]) == 216
    violations = Counter()
    all_sales = 0
    for r in doc["rows"]:
        dates = schedule[r["window"],r["scenario"]]
        events = doc["sales"].get(r["id"],[])
        result = walk(r,events,dates,op,cl,costs[r["scenario"]])
        assert result[2]==0
        all_sales += len(events)
        if r["restart"]:
            violations[r["restart"]["time"]] += 1
        if r["id"]=="full/base/1000/limited/relaxed":
            print("1000 full base limited: proof count, best then, both gates, funded",result)
            assert result == (15,9_291_395,0,10)
    assert all_sales == 593 and sum(violations.values())==9
    sy = doc["synthetic"]
    assert [r["eligible"] for r in sy["three_losses"]] == [
        0,16*M,12*M,16*M,0,0,0,13*M,0,0]
    assert [r["committed"] for r in sy["three_losses"]] == [
        0,0,0,0,8*M,0,0,0,6_500_000,0]
    assert all(r["locked"]==reserve(1000*M) for r in sy["three_losses"])
    ratchet = sy["ratchet"]
    assert ratchet["locked_after"]==ratchet["new_floor"]==reserve(
        ratchet["initial_locked"]+ratchet["operating"]+ratchet["hypothetical_net"])
    assert ratchet["free_after"]+ratchet["withdrawn"]==ratchet["free_before"]
    print("PASS 24 thresholds, 216 historical balances,",all_sales,"sales, stale events",dict(violations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    raw = (json.dumps(calculate(), indent=2, sort_keys=True)+"\n").encode()
    path = ROOT/"thresholds.json"
    parser.add_argument("--audit", action="store_true")
    options = parser.parse_args()
    if options.write:
        path.write_bytes(raw)
    assert raw == path.read_bytes()
    print("PASS 8 profiles, 7 challenges, minimum and one micro below")
    if options.audit or not options.write:
        audit()
