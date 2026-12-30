"""Independent integer reconstruction. Monetary values are agorot or USD cents."""
from hashlib import sha256
import json
from pathlib import Path

TEAM = Path(__file__).resolve().parents[1]
PLAN = "0291ca30e6b6794157393a2da1065a5ed5a3c5be678a79ca44db6851cd4ba0e1"
PROFILE = (1000,1100,1400,1650,1800,1950,2050,1950,1600,1400,1100,1000)
START, COST = 4_000_000, 5_400_000


def ceiling(n, d):
    return -(-n//d)


def buy(cents):
    return cents * 1791 // 500


def required(agorot):
    cents = ceiling(agorot*500,1791)
    assert buy(cents) >= agorot and (not cents or buy(cents-1) < agorot)
    return cents


def sell(agorot, rate=360):
    return agorot * 199 // (2*rate)


def volumes(stress):
    years = [(199**y,200**y) if stress!="flat" else (1,1) for y in range(10)]
    amounts = [k*n//d for n,d in years for k in PROFILE]
    if stress != "no_repair":
        amounts[60] = 0
    return amounts


def rebuild(use, loan, stress="base", *, price=35):
    start_usd = 1_250_000 if loan else 2_000_000
    converted = buy(start_usd)
    idle = START-start_usd
    original_debt = COST//2 if loan else 0
    local = converted+original_debt-COST
    assert local >= 0 and idle >= 0
    initial_local = local
    kwh = volumes(stress)
    exports = [v*(100-use) for v in kwh]
    invoices = [v*price//100 for v in exports]
    receipts = [0,0]+invoices
    missed = 0
    if stress == "missed":
        missed, receipts[8] = invoices[6], 0
    records = []
    debt = original_debt
    benefit = 0
    cash = -COST
    for m in range(1,121):
        used = kwh[m-1]*use
        off = used*60//100
        benefit += off
        repair = 360_000 if m == 61 and stress != "no_repair" else 0
        interest = debt//200
        principal = min(debt,45_000)
        debt -= principal
        assert debt == max(0,original_debt-45_000*m)
        incoming = receipts[m-1]
        cash += incoming - 6000 - repair - interest
        # Compute cash from the opening endowment, paid expenses and remaining debt.
        post = converted + cash + debt
        amount = required(-post) if post < 0 else 0
        assert amount <= idle
        idle -= amount
        local += incoming - 6000 - repair - interest - principal + buy(amount)
        converted += buy(amount)
        assert local == cash + debt + converted >= 0
        assert not amount or local <= 3
        assert used + exports[m-1] == 100*kwh[m-1]
        records.append(dict(month=m,kwh=kwh[m-1],used_hundredths=used,export_hundredths=exports[m-1],
                            saved=off,invoiced=invoices[m-1],received=incoming,upkeep=6000,repair=repair,
                            interest=interest,principal=principal,debt=debt,topup_usd=amount,
                            topup_ils=buy(amount),idle_usd=idle,local_ils=local,
                            cumulative_cash=cash,cumulative_benefit=cash+benefit,
                            cash_ceiling_usd=sell(max(0,incoming-6000-repair-interest-principal))))
    assert sum(invoices) == sum(receipts)+missed and receipts[:2] == [0,0]
    assert receipts[120:] == invoices[-2:]
    assert not debt and sum(v["principal"] for v in records)==original_debt
    assert sum(v["interest"] for v in records) == (411_750 if loan else 0)
    assert initial_local + sum(v["topup_ils"]-v["principal"] for v in records) + cash + COST == local
    return records


def total(records,k):
    return sum(v[k] for v in records)


def threshold(records, missed=False):
    # Search all lower whole prices using only elapsed, collectible production.
    costs = COST + sum(total(records,k) for k in ("upkeep","repair","interest"))
    volumes = [r["export_hundredths"] for r in records[:118] if not (missed and r["month"]==7)]
    def margin(p):
        return sum(p*x//100 for x in volumes) - costs
    assert margin(35)==records[-1]["cumulative_cash"]
    p = ceiling(100*costs,sum(volumes))
    while margin(p) < 0:
        p += 1
    assert margin(p-1) < 0 <= margin(p)
    return p,margin(p-1),margin(p)


def recovery(records,key):
    positive = [r["month"] for r in records if r[key] >= 0]
    last_negative = max((r["month"] for r in records if r[key] < 0),default=0)
    return dict(first=min(positive,default=None),
                through_end=last_negative+1 if last_negative < len(records) else None)


def exit_case(end,rate):
    local, idle = end["local_ils"], end["idle_usd"]
    balance = idle + sell(local,rate)
    sale = max(0,ceiling((START-idle)*rate*2,199) - local)
    assert idle + sell(local+sale,rate) >= START
    if sale:
        assert idle + sell(local+sale-1,rate) < START
    return dict(cash_change_usd=balance-START,end_usd=balance,required_sale_ils=sale)


def entry(loan, start):
    equity = COST//2 if loan else COST
    setup = 1_250_000 if loan else 2_000_000
    data = dict(equity_ils=equity, minimum_equity_usd=required(equity),
                equity_shortfall_usd=max(0,required(equity)-start),setup_usd=setup,start_usd=start)
    if setup <= start:
        data.update(idle_usd=start-setup, local_reserve_ils=buy(setup)-equity)
    return data


def analysis(records, missed=False):
    end = records[-1]
    exits = {label:exit_case(end,n) for label,n in (("3.24",324),("3.60",360),("3.96",396))}
    facts = {k:total(records,k) for k in ("kwh","used_hundredths","export_hundredths",
             "invoiced","received","saved","principal","interest","upkeep","repair","topup_ils","topup_usd")}
    without = [r["local_ils"]-total(records[:i],"topup_ils") for i,r in enumerate(records,1)]
    equivalent = facts["saved"]*5//18
    ceiling_y1 = [r["cash_ceiling_usd"] for r in records[:12]]
    return dict(**facts, cash_after_costs_ils=end["cumulative_cash"],
                with_savings_ils=end["cumulative_benefit"], bill_comparison_usd=equivalent,
                with_savings_usd=exits["3.60"]["cash_change_usd"]+equivalent,
                first_topup=next((r["month"] for r in records if r["topup_usd"]),None),
                max_deficit_ils=max(0,-min(without)), closing_cash_ils=end["local_ils"],
                idle_usd=end["idle_usd"], ending_debt_ils=end["debt"],
                exits=exits, cash_recovery=recovery(records,"cumulative_cash"),
                benefit_recovery=recovery(records,"cumulative_benefit"),
                pending=total(records[118:],"invoiced"), defaulted=records[6]["invoiced"] if missed else 0,
                export_threshold_agorot=threshold(records,missed)[0],
                yr1_max_cash_ceiling_usd=max(ceiling_y1),yr1_target_months=sum(c>=400_000 for c in ceiling_y1),
                yr1_spendable_after_capital_months=sum(r["cumulative_cash"]>0 for r in records[:12]))


def cross_check(use, loan, series):
    normal = series["base"]
    missed = series["missed"]
    assert normal[:8] == missed[:8]
    assert normal[8]["received"] == normal[6]["invoiced"] > 0 and missed[8]["received"] == 0
    assert normal[-1]["cumulative_cash"] - missed[-1]["cumulative_cash"] == normal[6]["invoiced"]
    assert normal[60]["kwh"] == normal[62]["received"] == 0
    assert normal[60]["repair"] == 360_000 and normal[60]["received"] == normal[58]["invoiced"] > 0
    assert normal[60]["upkeep"] == 6000 and normal[60]["debt"] == normal[60]["principal"] == 0
    assert series["no-repair"][60]["repair"] == 0 and series["no-repair"][62]["received"] > 0
    assert normal[119]["received"] == normal[117]["invoiced"]
    assert total(normal,"invoiced") - total(normal,"received") == total(normal[118:],"invoiced")
    local = threshold(normal)[0]
    # Exhaustive whole prices from zero protect against nonmonotonicity from FX rounding.
    for p in range(local+8):
        sample = rebuild(use,loan,price=p)
        if p < local:
            assert all(v["cumulative_cash"] < 0 for v in sample)
        change = exit_case(sample[-1],360)["cash_change_usd"]
        if p == local:
            assert sample[-1]["cumulative_cash"] >= 0 and change < 0
            at_threshold = change
        if change >= 0:
            assert p > local
            return local,p,at_threshold
    raise AssertionError("Unresolved break-even")


def unique(pairs):
    obj = dict(pairs)
    assert len(obj) == len(pairs)
    return obj


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert sha256((TEAM/"Plan.md").read_bytes()).hexdigest() == PLAN
    paths, small, boundaries = {}, {}, {}
    for use in (30,75):
        for loan in (False,True):
            form = "loan" if loan else "cash"
            label = f"{use}-{form}"
            small[form] = dict(entry=entry(loan,800),status="blocked_before_fx",rows=[],cash_usd=800)
            series = {}
            for tag,stress in (("base","base"),("no-degrade","flat"),
                               ("no-repair","no_repair"),("missed","missed")):
                rows = rebuild(use,loan,stress)
                series[tag] = rows
                totals = analysis(rows,stress=="missed")
                assert totals["cash_recovery"] == {"first":None,"through_end":None}
                assert totals["yr1_target_months"] == 0 and totals["with_savings_ils"] > 0
                paths[f"{label}-{tag}"] = dict(status="illustration",entry=entry(loan,START),
                                                totals=totals,rows=rows)
            boundaries[label] = list(cross_check(use,loan,series))
    # Read the submitted ledger only after constructing the independent expectations.
    ledger = json.loads((TEAM/"Owner.json").read_bytes(),object_pairs_hook=unique)
    assert set(ledger)=={"cases","small","units"} and ledger["units"]=="USD cents and ILS agorot, energy as marked"
    assert set(ledger["cases"])==set(paths)
    assert json.dumps(ledger["small"],sort_keys=True)==json.dumps(small,sort_keys=True)
    for key,expected in paths.items():
        assert json.dumps(ledger["cases"][key],sort_keys=True)==json.dumps(expected,sort_keys=True),key
    baseline = [p["totals"] for k,p in paths.items() if k.endswith("-base")]
    months = [p["benefit_recovery"]["first"] for p in baseline]
    assert months == [104,113,80,86]
    assert list(boundaries.values())==[[54,55,-3752],[57,58,-9676],[150,152,-18093],[160,161,-4882]]
    assert baseline[-1]["first_topup"]==38 and baseline[-1]["topup_usd"]==360_895
    assert baseline[-1]["max_deficit_ils"]==1_292_715
    # Whole percentage points either side of the first financing shortfall.
    assert all(total(rebuild(u,True),"topup_usd")==0 for u in range(34))
    near, over = rebuild(33,True), rebuild(34,True)
    assert min(r["local_ils"] for r in near)==near[60]["local_ils"]==5953 and total(near,"topup_usd")==0
    assert total(over,"topup_usd")==over[60]["topup_usd"]==6947
    assert over[60]["local_ils"]-over[60]["topup_ils"]==-24882
    return dict(cases=len(paths), months=sum(len(p["rows"]) for p in paths.values()),
                blocked_small=len(small), recovered_cash=0, benefit_months=months,
                price_local_usd_and_gap_cents=boundaries, first_topup_month=38,
                high_use_loan_topup_cents=360_895, unfunded_gap_agorot=1_292_715,
                first_whole_use_percent_requiring_topup=34)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
