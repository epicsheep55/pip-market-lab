"""Offline, display-only dollar hurdles for Pip.

The measured deposits below are an anonymous public RPC observation made at
2026-12-24T15:20:39Z. They are never proposed as signing inputs.
This module contains no network, key, order, wallet, or execution code.
"""
from __future__ import annotations
from decimal import Decimal as D, ROUND_DOWN, localcontext
from dataclasses import dataclass

LAMPORTS = D(1_000_000_000)
MICRO = D(1_000_000)
SPL_DEPOSIT = 754_475
EXTENSION_DEPOSIT = 767_350
FEE_CEILING = 50_000
GLOBAL_RENT_RESERVE = 5_000_000


@dataclass(frozen=True)
class Costs:
    principal: D
    basis: D
    deposit: D
    exit_fee: D
    immediate_cushion_ceiling: D
    trigger_stop_pct: D
    trigger_first_pct: D
    trigger_second_pct: D
    exit_minimum_raw: int
    frictionless_move_pct: D
    quote_move_pct: D | None
    same_notional: bool


def _positive(value):
    if type(value) not in (D, str, float, int):
        raise ValueError("expected a number")
    d = D(str(value))
    if not d.is_finite() or d <= 0:
        raise ValueError("non-positive or non-finite")
    return d


def model(plan, sol_usd, *, cap=".82", min_entry=".42", token_2022=True,
          new_token=True, new_wsol=True, fee=FEE_CEILING,
          quoted_in=None, quoted_out=None) -> Costs:
    """Simulate a balance profile at USDC=$1. Returns estimates, never clearance.

    cap=min(original upper ticket, current equity/10). The full measured
    reserve is used for sizing. Only accounts actually created enter basis.
    A scaled quote is illustrative only. The route at another size may differ.
    """
    if not all(type(v) is bool for v in (token_2022,new_token,new_wsol)):
        raise ValueError("account flags must be explicit")
    if type(fee) is not int or not 1 <= fee <= FEE_CEILING:
        raise ValueError("invalid fee")
    if not ((quoted_in is None and quoted_out is None) or all(
        type(v) is int and 1 <= v < 2**64 for v in (quoted_in, quoted_out))):
        raise ValueError("quote pair must be positive integer units")
    with localcontext(prec=64):
        p, sol, cap, lower = map(_positive, (plan,sol_usd,cap,min_entry))
        if not lower <= p <= cap <= 1 or p*MICRO != int(p*MICRO):
            raise ValueError("invalid planned principal")
        if quoted_in is not None and p*MICRO != quoted_in:
            raise ValueError("quote does not match the screened size")
        unit = sol/LAMPORTS
        f = FEE_CEILING*unit
        if lower + (GLOBAL_RENT_RESERVE + FEE_CEILING)*unit > cap:
            raise ValueError("no room for the minimum and reserve")
        token = EXTENSION_DEPOSIT if token_2022 else SPL_DEPOSIT
        reserve = (token + SPL_DEPOSIT)*unit
        principal = min(p, cap - reserve - f).quantize(D(".000001"), rounding=ROUND_DOWN)
        deposit = (new_token*token + new_wsol*SPL_DEPOSIT)*unit
        cost = principal + fee*unit + deposit
        cushion = D(".97")*principal - f - D(".85")*cost
        # Strict inequality for the stop. The 95% network check is inclusive.
        threshold = max(int((D(".85")*cost+f)*MICRO)+1,
                        int(((D(".95")*principal+f+fee*unit)*MICRO)
                            .to_integral_value(rounding="ROUND_CEILING")))
        def move(x):
            return 100*(x/principal-1)
        illustrated = None
        if quoted_in is not None:
            illustrated = move((cost+f)*quoted_in/quoted_out)
        return Costs(principal,cost,deposit,f,cushion,move(D(".85")*cost),
                     move(D("1.20")*cost),move(D("1.40")*cost),threshold,
                     move(cost+f),illustrated,quoted_in is not None and principal==p)


def fresh_mint_capacity(*, start_lamports=10_000_000, first_bridge=True,
                        fee=21_000, exits=1, token_2022=True):
    """Upper bound from native SOL alone for sequential distinct mints.

    Assumes no refunds, replenishment, extra bills or failed submissions,
    WSOL setup only once, zero holdings after each cycle and no other checks.
    Neither a profit forecast nor a feasible trade count.
    """
    if (type(start_lamports) is not int or not 0 <= start_lamports <= 100_000_000
            or type(first_bridge) is not bool or type(token_2022) is not bool
            or type(exits) is not int or not 1 <= exits <= 3
            or type(fee) is not int or not 1 <= fee <= FEE_CEILING):
        raise ValueError("unknown native balance constraints")
    available, count = start_lamports, 0
    deposit = EXTENSION_DEPOSIT if token_2022 else SPL_DEPOSIT
    while available:
        reserve = deposit + (SPL_DEPOSIT if first_bridge and not count else 0)
        if available - fee - reserve < 1_000_000 + 3 * FEE_CEILING:
            break
        available -= fee*(1 + exits) + reserve
        count += 1
    return count, available
