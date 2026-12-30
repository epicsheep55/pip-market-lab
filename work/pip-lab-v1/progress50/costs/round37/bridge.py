"""Synthetic account-state controls. No market or application objects are built."""
from fractions import Fraction as F

BASE = dict(
    listing=0, before=0, after=0, decimals=9, program="spl", canonical=True,
    quarantine=False, delegate=False, grant=0, close=False, frozen=False,
    native=754475, lamports=754475, end_lamports=754475, other_owner=False,
    forward=True, reverse=True, setup=False, intermediate=True,
    cleanup=False, duplicate=False, shared=False, target_2022=False,
    target_raw=0, target_quarantine=False, target_mint="candidate",
    balance_lag=0, finalized_gap=0, simulation_gap=0,
    observation_age=0, reservation_age=0, reservation_match=True,
    quote_age=0, check_age=0, measured=True,
    refund=0, partial=False, held=754475, rent=0, fee=50000,
)
DEPOSIT = 754_475
U64 = 2**64-1


def fresh_and_complete(c):
    """Additional evidence inputs omitted from the compact owner projections."""
    # book.py 419-424. Relative to the last time the aggregate slot advanced.
    age = c.get("advance_age",0)
    if type(age) is not int or not 0 <= age <= 30 or c.get("slot_back",False):
        return False
    # rpc.py 132-152. No listing in a complete map differs from missing maps.
    if not c.get("maps_present",True) or c.get("duplicate_record",False):
        return False
    if c["listing"] is not None and c.get("parsed_grant") is not None:
        return False
    # Distinct from raw delegated_amount, checked by the identity owner.
    if c.get("unverified_fee",False) or not c.get("balances_equal",True):
        return False
    return True


def inspect(c, modules):
    """Report all detached checks, without implying an actual evaluation order."""
    checks = {role:modules[role]["accepts"](c) for role in
              ("churn","distance","impulse","range_room","separation")}
    checks["evidence"] = fresh_and_complete(c)
    charge = modules["reversal"]["charge"](c)
    checks["reversal"] = charge is not None
    receipts = modules["breadth"]["evaluate"](c)
    checks.update(receipts)
    failures = [name for name,ok in checks.items() if not ok]
    if failures:
        status = "hold"
    elif charge:
        status = "create"
    elif not c["forward"] and not c["reverse"]:
        status = "unused"
    else:
        status = "reuse"
    return dict(status=status, rejected_by=failures, local_reverse=checks["impulse"],
                book_only=checks["book_only"], incremental_lamports=None if failures else charge)


def synthetic(modules):
    """Adversarial combinations with a local pass followed by a necessary hold."""
    local = []
    def add(name, changes, status, misleading=None):
        c = BASE|changes
        result = inspect(c,modules)
        assert result["status"] == status, (name,result,status)
        if misleading:
            assert result[misleading] is True and status=="hold"
        local.append(dict(name=name, changes=changes, **result))
    add("fresh empty bridge",{},"reuse")
    add("existing nonzero bridge and separate unoccupied target",
        dict(listing=1,before=1,after=1,lamports=DEPOSIT+1,end_lamports=DEPOSIT+1,
             target_raw=None),"reuse")
    add("unsigned maximum in listing cannot cover positive reserve",
        dict(listing=U64,before=U64,after=U64,lamports=U64,end_lamports=U64),"hold","local_reverse")
    add("maximum reconciled arithmetic with historical reserve",
        dict(listing=U64-DEPOSIT,before=U64-DEPOSIT,after=U64-DEPOSIT,
             lamports=U64,end_lamports=U64),"reuse")
    add("listed zero amount missing before setup",
        dict(before=None,lamports=None,setup=True),"hold","local_reverse")
    add("expired slot despite a new observation",dict(advance_age=31),"hold","local_reverse")
    add("last accepted slot age",dict(advance_age=30),"reuse")
    add("regressed slot",dict(slot_back=True),"hold","local_reverse")
    add("missing slot age",dict(advance_age=None),"hold","local_reverse")
    add("missing complete inventory",dict(maps_present=False),"hold","local_reverse")
    add("repeated record",dict(duplicate_record=True),"hold","local_reverse")
    add("parsed grant supplied as numeric zero",dict(parsed_grant=0),"hold","local_reverse")
    add("unknown fee",dict(unverified_fee=True),"hold","local_reverse")
    add("native payer changed",dict(balances_equal=False),"hold","local_reverse")
    add("local book permits a full refund but payer rejects",dict(refund=DEPOSIT),"hold","book_only")
    add("setup masks a partial credit in book alone",
        dict(rent=DEPOSIT,refund=DEPOSIT,partial=True),"hold","book_only")
    add("existing balance preserved with setup",
        dict(listing=13,before=13,after=13,lamports=DEPOSIT+13,end_lamports=DEPOSIT+13,
             setup=True,target_2022=True),"reuse")
    add("bridge created on forward then available to return",
        dict(listing=None,before=None,lamports=None,setup=True),"create")
    add("later route would require unsupported additional setup",
        dict(listing=None,before=None,after=None,forward=False,intermediate=False,
             native=None,lamports=None,end_lamports=None),"hold")
    add("missing final record outside both write sets",
        dict(forward=False,intermediate=False,reverse=False,after=None,end_lamports=None),"unused")
    return local


def challenge(modules):
    rows = []
    for name, changes, expected in modules["critic"]["fixtures"]():
        result = inspect(BASE|changes,modules)
        rows.append(dict(name=name, changes=changes, expected=expected, **result))
    assert rows and len({x["name"] for x in rows}) == len(rows)
    return rows


def native_checks(payer, fee, actual, measured, previous=0):
    # admission.py 344-374, session.py 487-489. This is a later debit
    # requirement only, not a claim about the initial gas or account balance.
    quantities = (payer,fee,actual,previous)
    return all(type(n) is int for n in quantities) and (
        0 <= previous < 3 and 1 <= fee <= 50_000 and 0 <= actual <= 5_000_000
        and (measured is None or (type(measured) is int and actual <= measured <= 5_000_000))
        and payer >= actual+fee+1_000_000+150_000*(1+previous))


def cash(modules, study, conditional, prices, rents):
    """Pair existing/new balances and check original study against new boundaries."""
    rates = {name:F(prices[name]["price"]) for name in ("sol","usdc")}
    assert rates == {k:F(study[k]) for k in rates}
    by_size = {r["size"]:r["lamports"] for r in rents["records"]}
    assert by_size[165] == DEPOSIT
    def key(r):
        return tuple(r[k] for k in ("capital_cents","tier_bps","size"))
    old = {key(r)+(r["bridge"],): r for r in conditional["rows"]}
    assert len(old) == len(conditional["rows"]) == 24
    pairs = modules["efficiency"]["compare"](study)
    assert len(pairs) == len({key(row)+(row["entry"],) for row in pairs}) == 24
    for row in pairs:
        a,b = (old[key(row)+(flag,)] for flag in (0,1))
        assert a["principal"] == b["principal"] == row["principal"]
        assert a["reserve_measured"] == b["reserve_measured"]
        assert a["reserve_lamports"] == b["reserve_lamports"]
        if row["entry"] == 50_000:
            assert (row["needed_without"],row["needed_with"]) == (a["recover"],b["recover"])
            assert (row["room_without"],row["room_with"]) == (a["possible"],b["possible"])
        assert row["avoid_lamports"] == DEPOSIT and row["same_capital_saving"] == 0
        assert row["avoid_microdollars"] == DEPOSIT*rates["sol"]/1000
        row["sizing_reserve_lamports"] = a["reserve_lamports"]
        # The bridge must still be reserved for a measured ticket even when reused.
        destination = by_size[row["size"]]
        reserve = destination + DEPOSIT if a["reserve_measured"] else None
        assert (reserve or 5_000_000) == row["sizing_reserve_lamports"]
        assert (a["rent_lamports"],b["rent_lamports"]) == (destination,destination+DEPOSIT)
        for flag,rent in (("without",destination),("with",destination+DEPOSIT)):
            fee = row["entry"]
            raw_minimum = rent+fee+1_150_000
            assert native_checks(raw_minimum,fee,rent,reserve)
            assert not native_checks(raw_minimum-1,fee,rent,reserve)
            if reserve is not None:
                assert not native_checks(10_000_000,fee,reserve+1,reserve)
            row["payer_floor_"+flag] = raw_minimum
            # Confirm direct restoration by its two adjacent integer receipts.
            debit = row["principal"]*max(F(1),rates["usdc"])
            need = debit+(fee+50_000+rent)*rates["sol"]/1000
            gross = row["needed_"+flag]
            assert (gross-1)*min(F(1),rates["usdc"]) < need <= gross*min(F(1),rates["usdc"])
        assert row["payer_floor_with"] - row["payer_floor_without"] == DEPOSIT
    return pairs


def controls(returns):
    # A delayed external credit remains a separate event in the synthetic ledger.
    rows = returns["comparison"]
    a,b = rows["no_return"],rows["month_boundary"]
    assert a["sale_row_after"] == b["sale_row_after"] == a["cash"]
    assert b["cash"]-a["cash"] == b["returned"] == a["reserved"] == 117999
    assert a["net"] == b["net"] == -7502 and a["held"] and not b["held"]
    return {"timing_example_only":True,"sale_cash":a["cash"],"later_credit":b["returned"],
            "net_unchanged":a["net"]}
