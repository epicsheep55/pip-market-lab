"""Offline arithmetic only. Inputs are scenarios, never quotes or orders."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path
import json
import sys
from costs import LIMIT, FACTOR, LOCKS, BRIDGE, FX, FEE, USD, audit, size

ROOT = Path(__file__).resolve().parent
SAT = D("0.00000001")
CENT = D("0.01")
TAKER = D("0.012")


def up(x):
    return x.quantize(CENT, rounding=ROUND_CEILING)


def down(x):
    return x.quantize(CENT, rounding=ROUND_FLOOR)


def gemini(ask, stressed):
    ask = D(ask)
    bid = down(ask*D(".999"))
    def fee(x):
        return up(x*TAKER) if stressed else x*TAKER
    def budget(n):
        x=n*SAT*ask
        return x+2*fee(x)
    sats=int(LIMIT/(ask*SAT))
    while sats>0 and budget(sats)>LIMIT:
        sats-=1
    assert budget(sats)<=LIMIT<budget(sats+1)
    ok=sats>=1000
    row=dict(ask=ask,bid=bid,minimum_two_fee_reserve=budget(1000),
             max_sats_at_two_fee_reserve=sats, both_legs_clear_quantity_floor_if_filled=ok)
    if ok:
        x=sats*SAT*ask
        z=sats*SAT*bid
        cost=x+fee(x)
        out=z-fee(z)
        row.update(entry_principal=x,buy_fee=fee(x),cash_including_buy_fee=cost,
                   roundtrip_envelope=budget(sats),exit_usd_before_fee=z,
                   sell_fee=fee(z),net_sale=out,pnl=out-cost,unspent=LIMIT-cost)
    return row


def direct_pool(dep, q, fee_bps, width_bps):
    # Scenario only. 9 decimal units for SOL and 6 for USDC. Price includes the modeled spread.
    half = D(width_bps)/20000
    keep = 1-D(fee_bps)/10000
    mid=D("61.29")
    bought=int(q*USD*keep/(mid*(1+half))*10**9)
    resale=int(D(bought)/10**9*mid*(1-half)*keep/USD)
    cash = resale*USD - (dep+2*FEE)*FX-q*USD
    return dict(principal=q*USD, received_lamports=bought, sale_micro_usdc=resale,
                network_fees=2*FEE*FX, new_lock=dep*FX, spendable_delta=cash)


def main():
    prices=("50000","79000","80000","80000.01","80078.12","80078.13","81027.66","81027.67","82000")
    exact = {p:gemini(p,False) for p in prices}
    rounded = {p:gemini(p,True) for p in prices}
    assert exact["80078.12"]["max_sats_at_two_fee_reserve"] == 1000
    assert exact["80078.13"]["max_sats_at_two_fee_reserve"] == 999
    assert rounded["80000"]["max_sats_at_two_fee_reserve"] == 1000
    assert rounded["80000.01"]["max_sats_at_two_fee_reserve"] == 999
    assert down(LIMIT/(1000*SAT*(1+TAKER)))==D("81027.66")
    assert exact["50000"]["max_sats_at_two_fee_reserve"]==1601
    convert={}
    for name,ask,floor in [("BTC",50000,D(".00000020")),("SOL",60,D(".00017")),("ETH",1500,D(".0000068"))]:
        base=LIMIT/ask
        assert base>=floor
        convert[name]=dict(illustrative_ask=ask,received_unrounded=base,displayed_reverse_minimum=floor,
                           proceeds_at_1pct_bid_discount=base*ask*D(".99"))
    accounts={**LOCKS,"bridge_only":BRIDGE}
    compare={k:audit(size(),v) for k,v in accounts.items()}
    # A SOL/USDC direct swap scenarios excludes a second new asset account.
    direct={k:direct_pool(accounts[k],size(),30,10) for k in ("bridge_only","reuse")}
    return dict(gemini=dict(entry_only_ceiling_usd=down(LIMIT/(1000*SAT*(1+TAKER))),
                            same_notional_two_fee_ceiling=down(LIMIT/(1000*SAT*(1+2*TAKER))),
                            exact_fees=exact,ceil_each_fee_cent_stress=rounded,
                            bid_break_even_gain_pct=100*((1+TAKER)/(1-TAKER)-1)),
                convert_no_external_costs=convert,account_scenarios=compare,
                direct_pool_sensitivity=direct)


if __name__=="__main__":
    result=main()
    payload=(json.dumps(result,indent=2,sort_keys=True,default=lambda d:format(d,"f"))+"\n").encode()
    if sys.argv[1:]==["--save"]:
        with (ROOT/"venue_examples.json").open("xb") as f:
            f.write(payload)
    elif sys.argv[1:]==["--check"]:
        if payload!=(ROOT/"venue_examples.json").read_bytes():
            raise ValueError("venue result mismatch")
        print("Venue examples match")
    elif not sys.argv[1:]:
        print(payload.decode())
    else:
        raise SystemExit("Use --save for first creation, --check for verification or no arguments")
