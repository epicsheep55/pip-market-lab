"""Synthetic, generic watch-only arithmetic. Never constructs or verifies a receipt."""
from decimal import Decimal
import re

RAW = ('entry_quote_raw','tokens_quote_raw','reverse_input_raw','return_quote_raw')
PAIRS = frozenset((*RAW,'impact_pct'))
SIZES = (500_000,750_000,800_000,820_000,1_000_000)


def _valid(planned,pair,verified,age_ms,span_ms):
    # A planned amount, an attempted request and a complete pair are separate facts.
    # The upstream source has to establish venue, market, route, receipt identity,
    # sealing within 12 seconds and the full reverse quantity before 'verified'.
    if verified is not True or type(planned) is not int or planned not in SIZES:
        return False
    if (type(age_ms) is not int or type(span_ms) is not int or
            not 0<=span_ms<=12_000 or not span_ms<=age_ms<=60_000):
        return False
    if (type(pair) is not dict or pair.keys()!=PAIRS
            or any(type(k) is not str for k in pair)
            or any(type(pair[k]) is not int or not 0<pair[k]<2**64 for k in RAW)):
        return False
    if (pair['entry_quote_raw']!=planned
            or pair['reverse_input_raw']!=pair['tokens_quote_raw']):
        return False
    value = pair['impact_pct']
    return (type(value) is str and 0<len(value)<=40
            and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',value) is not None
            and Decimal(value)<=100)


def assess(planned,gas,pair,*,verified=False,age_ms=None,span_ms=None):
    """Return only a reference-screen diagnostic, never a vote or trading authority.

    planned and back are raw USDC. gas is the supplied per-leg micro-USD estimate.
    Only the generic reference screen at par is represented. No bound USD-rate
    preview, deposit, later sale, estimate before quotes or realized cash enters.
    Times are whole milliseconds since entry at review and between issue times.
    """
    valid = _valid(planned,pair,verified,age_ms,span_ms)
    out = dict(coverage=valid,exact_half=valid and planned==500_000,
               verdict='unavailable',before_rent=True,assumed_par=True,
               principal=None,entry_with_fee_micro=None,fees_micro=None,
               net_micro=None,need_back=None,shortfall_micro=None,
               restore_before_rent=None,synthetic=True,verified_trades=0,live_authority=False)
    if not valid:
        return out
    out.update(principal=planned)
    if Decimal(pair['impact_pct'])>1:
        out.update(verdict='impact_veto')
        return out
    # A non-calm reference screen chooses 5% of $10 for all three profiles.
    if type(gas) is not int or (gas!=20_000 and not (planned==500_000 and gas==30_000)):
        out.update(verdict='unpriced')
        return out
    fees = 2*gas
    # The guaranteed sale minimum already incorporates swap charges.
    # Deduct each network estimate once. The 95% test uses principal alone.
    back = pair['return_quote_raw']
    need = (19*planned+19)//20 + fees
    out.update(verdict='meets_95' if back>=need else 'fails_95',
               entry_with_fee_micro=planned+gas,fees_micro=fees,
               net_micro=back-fees,need_back=need,
               shortfall_micro=max(0,need-back),restore_before_rent=planned+fees)
    return out
