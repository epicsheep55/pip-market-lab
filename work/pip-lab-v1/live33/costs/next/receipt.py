"""Normalize one operator-provided summary only. No price or wallet access."""
import re


def _millionths(value):
    if type(value) is not str or not re.fullmatch(r'(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,6})?',value):
        raise ValueError('Expected an unsigned decimal string within six places')
    whole,_,part = value.partition('.')
    return int(whole)*1_000_000+int(part.ljust(6,'0'))


def reference_tally(receipt):
    fields = {'input_usdc','quoted_return_usdc','gap_pct','indicative',
              'executed','includes_wallet_fees'}
    if (type(receipt) is not dict or receipt.keys()!=fields or any(type(k) is not str for k in receipt)
            or receipt['indicative'] is not True or receipt['executed'] is not False
            or receipt['includes_wallet_fees'] is not False):
        raise ValueError('Only the supplied indicative reference is in scope')
    p,q,pct = map(_millionths,(receipt['input_usdc'],receipt['quoted_return_usdc'],receipt['gap_pct']))
    if p!=500_000 or q!=499_842 or pct*p!=100_000_000*(p-q):
        raise ValueError('Different comparison or inconsistent units')
    return dict(entry=p,quoted=q,quoted_gap=p-q,minimum=None,coverage=False,net=None,
                after_cost_profit=None,verified_trades=0,live_authority=False)
