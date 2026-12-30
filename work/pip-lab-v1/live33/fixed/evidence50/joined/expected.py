"""Predictions derived before opening any integrated receipt. No lab modules imported."""
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PINS = {
    "operator/native/Registered.md":"05e1fba582e8b5bde12dfc87ba651f7fa0f3cb67e5ca24f5afb26c7179812c5c",
    "routing/actual/adapter.py":"054e76e9dba5da1555b51515fe1524928730f6c2c44f498f311e9313b1b880d9",
    "routing/actual/fixture.py":"9feaf7cf950e8f7fabd8837947ae3343eb2e2654e2608cb863240c6ae05db3d0",
    "routing/actual/Review.md":"6722027bfb8320f49d402b66af1bfbad263136ba75aaf600430974cd50726326",
    "operator/trial03/live/admission.py":"c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    "operator/trial03/live/preflight.py":"378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7",
    "operator/trial03/agents/trade.py":"c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "costs/eight/public/project.py":"3dafb55cb041e4d7252948503a7f4b1211d9d330197cac2c3110cbe3817e3adc",
    "routing/control/dispatcher.py":"0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9"
}

def canonical(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=True, separators=(",",":"), allow_nan=False).encode("ascii")


def method(name, bps):
    principal, cap = 600000, 800000
    unit = F(60,1000)  # micro-USD per lamport
    fee = 50000 * unit
    rate = F(10000-bps,10000)
    # This synthetic fixture uses the higher valid integer on both legs.
    # Do not replace an actual lower reported minimum by this convention.
    lot = ceil(principal * rate)
    back = ceil(lot * rate)
    stop_mark = min(lot, principal * F(97,100), back) - fee
    max_deposit = ceil((stop_mark / F(85,100) - principal - fee)/unit) - 1
    def charges(g):
        needed = ceil(principal * F(95,100) + 2*g)
        return dict(fee_each=int(g),need95=needed,recovery95=back>=needed,
                    net_before_deposit=int(back-2*g),need_to_restore=int(principal+2*g),
                    delta_before_deposit=int(back-2*g-principal))
    def deposit(lamports):
        if lamports is None:
            return dict(hold="unproved setup", entry=None, opening_ok=None, cash_restored=None,
                        min_funding_lamports=None)
        entry = principal + fee + lamports*unit
        cost = entry + fee
        return dict(lamports=lamports,locked=str(lamports*unit),entry=str(entry),
                    cap80=entry<=cap,cap62=entry<=620000,
                    min_funding_lamports=1000000+4*50000+lamports,
                    opening_strict_floor=str(entry*F(85,100)),
                    opening_ok=stop_mark>entry*F(85,100),
                    cash_break_even=ceil(cost),cash_restored=back>=cost,
                    delta_locked=str(back-cost),delta_if_fully_released=str(back-cost+lamports*unit))
    return dict(name=name,requested_bps=[bps,bps],reported_bps=[bps,bps],amount=principal,
                buy_nominal=principal,buy_min=lot,sell_in=lot,sell_nominal=lot,sell_min=back,
                reference=charges(20000),network=charges(fee),
                strict_opening_mark=str(stop_mark),max_deposit_for_opening=max_deposit,
                deposits={k:deposit(n) for k,n in (("none",0),("one",754475),("unproved",None),
                                                     ("two_as_negative",1508950))})


def predict():
    for source, pin in PINS.items():
        if sha256((ROOT/source).read_bytes()).hexdigest() != pin:
            raise ValueError("static source changed: "+source)
    unit = F(60,1000)
    def limit(reserve):
        return floor(800000 - (reserve+50000)*unit)
    return dict(
        source_hashes=PINS, synthetic_only=True, money_unit="micro-USD, exact fractions",
        book=dict(capital=8000000,equity=8000000,cash=7400000,mode="BALANCE",metadata_budget=10000000,
                  connected=False,armed=False,authorized=False,funded_flag_is_synthetic=True),
        calm_mid=dict(liquidity=51000,whales=None,decimals=6,spot=1,usdc=1,sol=60,
                      native=600000,reference=750000),
        hold_400000="guard floor", hold_800000="no large buyer evidence and no fee room",
        entry_sizing=dict(full_reserve=5000000,full_capacity=limit(5000000),refinement_needed=True,
                          example_refined_reserve=1508950,example_capacity=limit(1508950),
                          refined_lot=min(600000,limit(1508950)),unknown_reserve_lot=None,
                          max_reserve=floor((800000-600000)/unit-50000)),
        methods={name:method(name,bps) for name,bps in [("Order",74),("Build",75)]},
        reject=["different original lot","wrong pool or direction","reverse input changed",
                "stale proof","clock failure","unit mismatch","requested and reported bps differ"],
        caveat="A standard parser may accept a reported 75 after a request for 74. Flag this separately.",
        timer="No early dispatch or retries. An early wake can wait again only inside the original deadline.",
        independent_native_observations=0,real_orders=0,verified_sales=0,credit=0,live_authority=False)
