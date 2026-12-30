"""Pure timing and cash functions. All amounts in integer millionths of dollars."""
from collections import Counter
from dataclasses import dataclass

CASH, CAP, FACE = 8_000_000, 800_000, 620_000
NETWORK = 50_000
LAMPORTS = 1_000_000_000

def charge(mark, units=NETWORK):
    return -(-mark*units//LAMPORTS)

def admission(mark):
    reserve = charge(mark, 5_050_000)
    fees = charge(mark)
    bases = {"reuse":0, "target_165":754475,"target_170":767350,
             "target_165_and_bridge":754475*2,"target_170_and_bridge":767350+754475}
    return dict(minimum_required=400000+reserve, profile_required=420000+reserve,
                ticket_required=FACE+reserve, room=CAP-reserve, allowance=CAP,
                provisional=reserve, minimum_fits=400000+reserve<=CAP,
                ticket_fits=FACE+reserve<=CAP, principals=FACE*3,
                minimum_immediate_receipt=FACE*95//100+fees*2,
                stop_possible={key:97*FACE*LAMPORTS-100*mark*NETWORK >
                               85*(FACE*LAMPORTS+mark*(NETWORK+units))
                               for key,units in bases.items()})

@dataclass(frozen=True)
class Exit:
    second: int
    spot_num: int
    spot_den: int
    proceeds: int
    fee: int
    @property
    def net(self):
        return self.proceeds-self.fee

def follow(basis, checks, cover, rule):
    """Index 0 is reserved for purchase. No sale can reuse its trigger state."""
    assert cover in ("strict","observed") and rule in ("clock","separate") and len(checks)==16
    assert basis>=FACE
    due = 15
    gaps = Counter()
    decision = dict(reason="deadline", signal=None, signal_change=None)
    for j in range(1,14):
        obs = checks[j]
        if isinstance(obs,str):
            gaps[obs] += 1
            if cover == "strict":
                return dict(status="unresolved_check", reason=obs, missing_at=j, gaps=dict(gaps),
                            signal=None, due=None, recovered=None, change=None)
            continue
        if 100*obs.spot_num<=85*basis*obs.spot_den:
            trigger = "stop"
        elif rule=="separate" and obs.net>basis:
            trigger = "profit"
        else:
            continue
        due = j+2
        decision = dict(reason=trigger,signal=j,signal_change=obs.net-basis)
        break
    item = checks[due]
    if isinstance(item,str):
        return dict(**decision,status="unresolved_sale",failed_sale=item,missing_at=due,
                    gaps=dict(gaps),due=due,recovered=None,change=None)
    if decision["signal"] is not None:
        delta = item.second-checks[decision["signal"]].second
        assert 61<=delta<=179
    return dict(**decision,status="sold",due=due,gaps=dict(gaps),sale_fee=item.fee,
                recovered=item.net,change=item.net-basis)

def fill_cost(modern, mark, need_bridge, setup):
    assert setup in ("new","reuse")
    target = charge(mark,767350 if modern else 754475) if setup=="new" else 0
    bridge = charge(mark,754475) if need_bridge and setup=="new" else 0
    return dict(paid=FACE+charge(mark)+target+bridge, reserved=FACE+2*charge(mark)+target+bridge,
                target=target,bridge=bridge,buy_fee=charge(mark))

def ledger(rows,sol_change):
    opened = [x for x in rows if x["status"]!="no_entry"]
    closed = [x for x in opened if x["status"]=="sold"]
    remaining = [x for x in opened if x["status"]!="sold"]
    paid = sum(x["paid"] for x in opened)
    locked = sum(x["target"]+x["bridge"] for x in opened)
    assert sum(x["bridge"]>0 for x in opened)<=1
    receipts = sum(x["recovered"] for x in closed)
    open_cost = sum(x["paid"] for x in remaining)
    net = sum(x["change"] for x in closed)
    liquid = CASH-paid+receipts
    assert net-open_cost==liquid-CASH
    complete = len(opened)==len(closed)==3
    return dict(entries=len(opened),declined=3-len(opened),closed=len(closed),
                wins=sum(x["change"]>0 for x in closed),unresolved=len(remaining),open_debit=open_cost,
                gap_checks=sum(sum(x.get("gaps",{}).values()) for x in opened),locked=locked,
                buy_fees=sum(x["buy_fee"] for x in opened),sale_fees=sum(x["sale_fee"] for x in closed),
                reserve=sum(x["reserved"] for x in opened),paid=paid,recovered=receipts,net_closed=net,
                cash=liquid,terminal=None if remaining else liquid,
                before_deposits=None if remaining else liquid-CASH+locked,
                change=None if remaining else liquid-CASH,complete=complete,
                passive_sol=sol_change*len(opened),same_three_passive=3*sol_change)

def compare(base,candidate):
    deltas = []
    for a,b in zip(base["rows"],candidate["rows"],strict=True):
        assert a["rank"]==b["rank"] and a.get("paid")==b.get("paid")
        if a["status"]==b["status"]=="sold":
            deltas.append(b["change"]-a["change"])
    total = sum(deltas) if len(deltas)==3 else None
    strongest = max([0]+deltas)
    if total is not None:
        assert total==candidate["ledger"]["terminal"]-base["ledger"]["terminal"]
    return dict(matched=len(deltas),known_advantage=sum(deltas) if deltas else None,
                total_advantage=total,without_best=None if total is None else total-strongest)
