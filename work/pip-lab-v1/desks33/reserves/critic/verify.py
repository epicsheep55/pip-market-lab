"""Independent fixed-calendar USD cash-flow replay. All amounts are integer cents."""
from hashlib import sha256
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
PLAN = "08ca590182f065b1b84d39d6e82ebe01eae6580ffae217c54cd5994024c655d6"
UNIT = 10_000
TARGET = 400_000


def replay(dollars, share, policy, stress="base", *, loss_cents=None, fee_cents=None):
    core, liquid = dollars*share, dollars*10
    growth = dollars*100-core
    budget = core-liquid
    assert budget + liquid + growth == dollars*100
    fee = 10_000 if stress == "fee" else 200
    if fee_cents is not None:
        fee = fee_cents
    def lag(when):
        return int(stress == "delay" or (stress == "last" and when == 12))
    free = budget
    ledger = []
    # Columns are eventual receipts. A delayed month-12 maturity uses column 13.
    principal = [0]*14
    coupon = [0]*14
    impaired = False
    settled_net = 0
    cumulative_paid = 0
    for m in range(13):
        due, earned = principal[m], coupon[m]
        loss = 0
        if m == 1 and stress == "loss" and due:
            loss = due//20 if loss_cents is None else loss_cents
            assert 0 < loss <= due
            impaired = True
        free += due + earned - loss
        new = []
        if m == 0:
            size = max(0,(budget//3-fee)//UNIT)*UNIT
            new = [(term,size) for term in (1,2,3)]
        elif m <= 9 and due and not impaired:
            # Follow-up only. Reserve the whole remaining opening principal, including
            # recovery of the opening fees, before sizing any additional units.
            idle = budget - ledger[0]["placed"] if policy == "earned" else 0
            size = max(0,(free-fee-idle)//UNIT)*UNIT
            if policy in ("payout","control"):
                size = min(size,due)
            new = [(3,size)]
        rate = 0 if stress == "zero" and m >= 4 else 3
        offers = [(m+term, value, rate*term*value//1_000) for term,value in new]
        if any(interest <= fee for _,_,interest in offers):
            offers = []
        placed, costs = sum(v for _,v,_ in offers), len(offers)*fee
        assert placed + costs <= free
        for when, value, interest in offers:
            assert value > 0 and value%UNIT == 0 and interest > fee
            assert m < when <= 12
            principal[when+lag(when)] += value
            coupon[when+lag(when)] += interest
        free -= placed + costs
        settled_net += earned - costs - loss
        locked = sum(principal[m+1:])
        # Residual earned profit gives a separate payout ceiling. It excludes principal
        # and every coupon outstanding in a future calendar column.
        available = min(free, max(0, settled_net - cumulative_paid))
        assert available == min(free, max(0, liquid + free + locked - core))
        paid = available if policy == "payout" else 0
        free -= paid
        cumulative_paid += paid
        wealth = free + liquid + locked
        assert wealth + cumulative_paid == core + settled_net
        assert free >= 0 and (not paid or wealth >= core)
        assert not (m > 9 and placed) and not (impaired and placed)
        ledger.append(dict(month=m, principal_received=due-loss, interest=earned, fee=costs,
                           loss=loss, placed=placed, cash=liquid+free, outstanding=locked,
                           paid=paid, core=wealth, halted=impaired,
                           past_maturity_unsettled=principal[m+1] if lag(m) else 0,
                           transferable_once=available))
    assert ledger[0]["paid"] == 0 and ledger[0]["interest"] == 0
    assert locked == principal[13]
    assert sum(r["placed"]-r["principal_received"]-r["loss"] for r in ledger) == locked
    assert settled_net == sum(r["interest"] - r["fee"] - r["loss"] for r in ledger)
    return ledger


def cases():
    result = {f"{size}-{pct}-base-{mode}": replay(size,pct,mode)
              for size in (8,40_000) for pct in (80,100)
              for mode in ("compound","control","payout")}
    for stress in ("delay","zero","fee","loss"):
        result[f"40000-80-{stress}-compound"] = replay(40_000,80,"compound",stress)
    return result


def metrics(rows):
    core = rows[0]["core"] + rows[0]["fee"]
    paid = [r["paid"] for r in rows[1:]]
    return dict(net=rows[-1]["core"]+sum(paid)-core, paid=sum(paid),
                fees=sum(r["fee"] for r in rows), gross=sum(r["interest"] for r in rows),
                peak_payout=max(paid), min_payout=min(paid), worst_shortfall=max(0,TARGET-min(paid)),
                met=sum(p>=TARGET for p in paid), closing_claim=rows[-1]["outstanding"])


def summary(rows, initial, pct):
    facts = metrics(rows)
    first, last = rows[0], rows[-1]
    core = initial * pct
    growth = initial*100-core
    first_larger = next((r["month"] for r in rows[1:] if 3*r["placed"] > first["placed"]), None)
    return dict(initial=initial*100, opening_core=core, opening_growth=growth, liquid_floor=initial*10,
                opening_demand_cash=first["cash"], opening_lock=first["outstanding"],
                closing_core_book=last["core"], closing_core_cash=last["cash"],
                cash_only_shortfall_to_core=max(0,core-last["cash"]),
                unwithdrawn_growth_wiped=last["core"], unwithdrawn_total=last["core"]+growth,
                first_roll_above_start=first_larger, net_including_paid=facts["net"],
                principal_due_after_horizon=facts["closing_claim"], principal_loss=sum(r["loss"] for r in rows),
                fees=facts["fees"], settled_interest=facts["gross"], paid=facts["paid"],
                payments_met=facts["met"], positive_transfers=sum(r["paid"]>0 for r in rows),
                max_paid=facts["peak_payout"], maximum_payment_shortfall=facts["worst_shortfall"])


def boundaries(base):
    # With no further commitments the three original coupons less three fees
    # exactly absorb a loss of $161.40 at the first maturity.
    for extra in (-1,0,1):
        impaired = replay(40_000,80,"compound","loss",loss_cents=16_140+extra)
        assert metrics(impaired)["net"] == -extra and all(not r["placed"] for r in impaired[1:])
    assert replay(40_000,80,"compound",fee_cents=2790)[0]["placed"] == 0
    assert replay(40_000,80,"compound",fee_cents=2789)[0]["placed"] == 2_790_000
    assert replay(3008,80,"payout")[0]["placed"] == 0
    admitted = replay(3009,80,"payout")
    assert [r["paid"] for r in admitted[:4]] == [0,0,0,60]
    # Only the final month-12 maturity settles late in this separate diagnostic.
    late = replay(40_000,80,"compound","last")
    assert late[:-1] == base[:-1]
    end = late[-1]
    assert end["past_maturity_unsettled"] == end["outstanding"] == 960_000
    assert end["interest"] == end["principal_received"] == 0
    assert end["cash"] == 2_322_290 and end["core"] == 3_282_290
    assert end["cash"] + 960_000 + 8640 == base[-1]["cash"]
    assert base[0]["cash"] == 409_400 and base[0]["transferable_once"] == 0
    shortfall = 3_200_000 - (base[0]["core"] - TARGET)
    assert shortfall == 400_600
    return dict(breakeven_loss=16_140, first_blocked_fee=2790, before_maturity_spendable=0,
                if_forced_opening_core_shortfall=shortfall, final_only_late_claim=end["outstanding"],
                final_only_late_cash=end["cash"], final_only_late_interest_excluded=8640)


def unique(items):
    mapping = dict(items)
    assert len(mapping) == len(items)
    return mapping


def buffer_check(generated):
    assert sha256((ROOT/"BufferPlan.md").read_bytes()).hexdigest() == (
        "972e957de30f156a821f5dad8419c7ccceab9a8c198b8e2247fb78d0f3388d62")
    extra = json.loads((ROOT/"Buffer.json").read_bytes(),object_pairs_hook=unique)
    assert extra["decision"] == "research_only_no_verified_product" and extra["missing_product_checks"]
    paths = {k:v for k,v in generated.items() if k.startswith("40000-80-base-")}
    assert len(paths) == 3
    core, reserve = 3_200_000, 150_000
    growth = 4_000_000-core-reserve
    assert growth == 650_000

    def stress(bp):
        # Floor what the impaired principal actually delivers, which implicitly
        # rounds the loss up to a cent. No replacement interest or new assets.
        need = {k:[max(0,core-r["cash"]-r["outstanding"]*(10_000-bp)//10_000)
                   for r in v] for k,v in paths.items()}
        worst = max(map(max,need.values()))
        assert all(max(values) == worst for values in need.values())
        return dict(first_month_by_case={k:values.index(worst) for k,values in need.items()},
                    required=worst, spare=reserve-worst, damage_over_buffer=max(0,worst-reserve))

    tests = {str(bp):stress(bp) for bp in (500,1000)}
    assert extra["buffer"] == dict(core_target=core, growth_after_buffer=growth, units="USD cents",
                                   opening_cash_buffer=reserve, tests=tests)
    assert tests["500"]["spare"] == 9900 and tests["1000"]["spare"] == -129600
    assert stress(535)["spare"] == 135 and stress(536)["spare"] == -144
    # Keep an exact $100 uncommitted after the first settlement. $94 was idle and
    # the other $6 recovers placement fees. Compare the actual cohort coupons.
    earned = replay(40_000,80,"earned")
    control = paths["40000-80-base-control"]
    compound = paths["40000-80-base-compound"]
    principal_excess = [r["placed"]-c["placed"] for r,c in zip(earned,control)]
    assert all(r["cash"] >= 410_000 for r in earned[1:])
    extra_coupon = sum(r["interest"]-c["interest"] for r,c in zip(earned,control))
    assert extra_coupon == sum(principal_excess)*9//1000 == 990
    assert earned[-1]["cash"]-core == 90_660 and compound[-1]["cash"]-earned[-1]["cash"] == 270
    assert extra["earned_only"] == dict(
        units="USD cents",added_over_opening=sum(principal_excess),cash_gain=earned[-1]["cash"]-core,
        first_additional_lot=next(i for i,v in enumerate(principal_excess) if v>0),
        extra_interest_over_control=extra_coupon,
        rows=[dict(month=r["month"], cash=r["cash"]-400_000, placed=r["placed"],
                   settled_interest=r["interest"]) for r in earned[1:]])
    return dict(buffer_5_spare=tests["500"]["spare"], buffer_10_gap=tests["1000"]["damage_over_buffer"],
                earned_only_increment=extra_coupon, pooled_principal_increment=270)


def verify():
    if not __debug__:
        raise RuntimeError("Use assertions")
    assert sha256((ROOT/"Plan.md").read_bytes()).hexdigest() == PLAN
    generated = cases()
    supplied = json.loads((ROOT/"USD.json").read_bytes(),object_pairs_hook=unique)
    assert supplied["units"] == "USD cents" and set(supplied["cases"]) == set(generated)
    for key, rows in generated.items():
        start, share = map(int,key.split("-")[:2])
        expected = dict(rows=rows, summary=summary(rows,start,share))
        # Serialized comparison distinguishes false, 0 and 0.0.
        assert json.dumps(expected,sort_keys=True) == json.dumps(supplied["cases"][key],sort_keys=True), key
        assert expected["summary"]["payments_met"] == 0
        if start == 8:
            assert all(r["core"] == start*share and r["placed"] == 0 for r in rows)
    base = generated["40000-80-base-compound"]
    compound = metrics(base)
    control = metrics(generated["40000-80-base-control"])
    payout = metrics(generated["40000-80-base-payout"])
    assert compound["net"] == 90_930 and control["net"] == payout["paid"] == 89_670
    extras = [a["placed"]-b["placed"] for a,b in zip(base,generated["40000-80-base-control"])]
    assert [value//UNIT for value in extras[1:10]] == [1,0,1,2,1,2,2,2,3]
    assert sum(extras) == 14*UNIT and sum(extras)*9//1000 == compound["net"] - control["net"]
    assert metrics(generated["40000-100-base-compound"])["net"] == 117_570
    assert metrics(generated["40000-100-base-payout"])["paid"] == 115_410
    assert [metrics(generated[f"40000-80-{k}-compound"])["net"] for k in ("fee","delay","zero","loss")] == [
        0,65_790,40_830,-30_360]
    return dict(cases=len(generated), months=sum(map(len,generated.values())),
                row_fields=len(base[0]), summary_fields=len(summary(base,40_000,80)),
                compound_net=compound["net"], control_net=control["net"], payout=payout["paid"],
                compounding_increment=compound["net"]-control["net"], worst_gap=payout["worst_shortfall"],
                covered_months=payout["met"], **boundaries(base), **buffer_check(generated))


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
