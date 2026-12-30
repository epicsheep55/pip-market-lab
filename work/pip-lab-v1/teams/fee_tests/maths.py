"""Exact arithmetic in micro-USD, micro-USDC and integer lamports."""
from fractions import Fraction as F
from decimal import Decimal, localcontext
from math import ceil, floor

from freeze import need

LAMPORTS = {165:754475, 170:767350}
SOL = F("61.29")
FACTOR = F("0.9680325452380952")
NETWORK = 50_000
MAX_RESERVE = 5_000_000
NATIVE = 10_000_000
MIN_GAS = 1_150_000
MIN = 420000
MAX = 820000
P = 620000
M = 1000000


def decimal(x, places=18):
    x = F(x)
    with localcontext() as context:
        context.prec = 60
        n = Decimal(x.numerator)/Decimal(x.denominator)
        return format(n, "."+str(places)+"f").rstrip("0").rstrip(".") or "0"


def usd(micro):
    return decimal(F(micro)/M, 24)


def tiers(equity):
    return [min(MAX,equity//10,max(MIN,equity*k//1000))//10000*10000 for k in (50,75,100)]


def size(equity, ticket, kind, sol=SOL, usdc=F(1)):
    need(type(equity) is int and type(ticket) is int and MIN<=ticket<=MAX,"profile")
    need(kind in LAMPORTS and sol>0 and F(".995")<=usdc<=F("1.005"),"rates")
    unit=F(sol)/1000
    cap=min(MAX,equity//10)
    low,high=min(F(1),usdc),max(F(1),usdc)
    minimum=ceil(MIN/low)
    unlock=minimum*high+(MAX_RESERVE+NETWORK)*unit
    target=max(minimum,floor(ticket/usdc))
    if unlock>cap:
        return None,None
    first=min(target,floor((cap-(MAX_RESERVE+NETWORK)*unit)/high))
    measured=LAMPORTS[kind]+LAMPORTS[165]
    final=min(target,floor((cap-(measured+NETWORK)*unit)/high)) if first<target else first
    need(minimum<=first<=final<=target,"sizing")
    return first,final


def minimum_principal(storage, sol=SOL, usdc=F(1), entry_lamports=NETWORK):
    lo,hi=min(F(1),usdc),max(F(1),usdc)
    slope=F(".97")*lo-F(".85")*hi
    excess=F(sol)/1000*(NETWORK+F(".85")*(storage+entry_lamports))
    return floor(excess/slope)+1


def calc(principal, held, sol=SOL, usdc=F(1), equity=8*M, factor=FACTOR):
    need(type(principal) is int and principal>0 and type(held) is int and held>=0,"integer cost units")
    need(sol>0 and F(".995")<=usdc<=F("1.005") and factor>0,"required rates")
    lo,hi=min(F(1),usdc),max(F(1),usdc)
    fee=F(sol)*NETWORK/1000
    rounded=100*ceil(fee/100)
    cap=min(equity//10,MAX)
    debit=principal*hi
    lock=F(sol)*held/1000
    opening=debit+fee+lock
    allowed=principal*F(".97")*lo
    trigger=F(".85")*opening
    floor_mark=trigger+fee
    margin=allowed-floor_mark
    flat=floor(principal*factor)
    flat_margin=min(flat*lo,allowed)-floor_mark
    budget_cash=(equity-F(sol)*NATIVE/1000)
    preliminary=ceil(MIN/lo)*hi+(NETWORK+MAX_RESERVE)*F(sol)/1000
    q95=ceil((F(".95")*debit+2*fee)/lo)
    screen=ceil((F(".95")*debit+2*rounded)/lo)
    mark=floor(floor_mark/lo)+1
    economic=(debit+2*fee)/lo
    cash=(opening+fee)/lo
    recover,positive=ceil(cash),floor(cash)+1
    max_lock=ceil(((allowed-fee)/F(".85")-debit-fee)*1000/sol)-1
    need((q95-1)*lo < F(".95")*debit+2*fee <= q95*lo,"recovery equality")
    need((mark-1)*lo <= floor_mark < mark*lo,"strict inequality")
    need((recover-1)*lo < opening+fee <= recover*lo,"return boundary")
    need((positive-1)*lo <= opening+fee < positive*lo,"strict cash")
    need((margin>0)==(held<=max_lock)==(principal>=minimum_principal(held,sol,usdc)),"upper mark")
    budget=(opening<=cap and debit<=budget_cash and NATIVE-held-NETWORK>=MIN_GAS and
            preliminary<=cap and principal*lo>=MIN and principal<=MAX)
    return dict(principal=principal,held_lamports=held,deposit_usd=usd(lock),opening_usd=usd(opening),
        fees_usd=usd(fee*2),rounded_screen_fee_usd=usd(rounded),all_in_usd=usd(opening+fee),
        first_reserve_usd=usd(preliminary),entry_fits=budget,all_in_fits=budget and opening+fee<=cap,
        mark_must_exceed_usd=usd(floor_mark),best_mark_usd=usd(allowed),margin_usd=usd(margin),
        flat_gross_micro=flat,flat_margin_usd=usd(flat_margin),flat_net_usd=usd(flat*lo-opening-fee),
        ticket_floor_from_mark=minimum_principal(held,sol,usdc),max_held_lamports=max_lock,
        immediate_exact=q95,immediate_rounded=screen,immediate_above_mark=mark,
        necessary_if_mark_passes=max(mark,screen) if margin>0 and budget else None,
        economic_restore=ceil(economic),economic_gain=floor(economic)+1,
        cash_restore=recover,cash_gain=positive,
        positive_rise_pct=decimal(100*(positive/(principal*factor)-1),10),
        flat_conditions=bool(margin>0 and budget and flat_margin>0 and flat>=screen))
