"""Local target-occupation predicate only. No route, funding or account approval."""
from fractions import Fraction


def _occupied(c):
    # Archived live/book.py observe:425–432,492 records mint membership.
    # A listed, unrelated WSOL balance occupies WSOL only. Route-specific
    # quarantine and independent preflight balance checks remain separate.
    occupied = set()
    if c['listing'] or c['quarantine']:
        occupied.add('WSOL')
    if c['target_raw'] or c['target_quarantine']:
        occupied.add(c['target_mint'])
    return occupied


def accepts(c):
    # The fixture's only ordinary target is 'candidate'. Even an empty bridge
    # cannot be the target: exchange.py check_order:206, preflight.py:169.
    # book.py can_enter:544–551 and receipt:681 reject occupied targets;
    # orders.py _program_binding:29–48 also rechecks absence or raw integer zero.
    raw = c['target_raw']
    return (c['target_mint'] == 'candidate'
            and (raw is None or (type(raw) is int and raw == 0))
            and c['target_quarantine'] is False
            and c['target_mint'] not in _occupied(c))


def _snapshot(c, *, cash, payer, sol_micro, marked_lots=()):
    # Synthetic par-USDC comparison only, with already marked managed lots.
    # rpc.py:364–366 separates payer lamports from token records. In this
    # interface c['lamports'] belongs to the bridge account, never the payer.
    # book.py:118–124,370–394,439–461 uses managed cash, native reserve and
    # managed lot values. The occupied set does not create a position slot.
    # The initial gas check (book.py:27,447) is separate from the subsequent
    # gas reserve charged against payer funds (admission.py:371–374).
    equity = cash + Fraction(payer * sol_micro, 1_000_000_000) + sum(marked_lots)
    return dict(occupied=_occupied(c), positions=len(marked_lots), equity=equity,
                payer=payer, initial_gas=payer >= 10_000_000)


def tests():
    blank = dict(listing=0, quarantine=False, target_mint='candidate',
                 target_raw=0, target_quarantine=False, target_2022=False,
                 lamports=754_475)
    positive = dict(blank, listing=10_000_000, lamports=10_754_475)
    absent = dict(blank, listing=None, lamports=None)
    examples = [
        (blank, True), (absent, True), (positive, True),
        (dict(positive, target_raw=None), True),
        (dict(positive, target_2022=True), True),
        (dict(blank, target_raw=1), False),
        (dict(positive, target_raw=1), False),
        (dict(positive, target_quarantine=True), False),
        (dict(absent, target_quarantine=True, target_raw=None), False),
        (dict(blank, target_mint='WSOL'), False),
        (dict(positive, target_mint='WSOL'), False),
        (dict(absent, target_mint='USDC'), False),
        (dict(absent, target_mint='owner'), False),
        (dict(blank, target_raw=False), False),
        (dict(blank, target_raw=-1), False),
        # A different quarantined mint is not the target. Other checks may veto.
        (dict(absent, quarantine=True), True),
    ]
    for c, expected in examples:
        assert accepts(c) is expected
    count = len(examples)
    for case, occupied in ((blank, set()), (absent, set()), (positive, {'WSOL'})):
        book = _snapshot(case, cash=7_000_000, payer=10_000_000, sol_micro=100_000_000)
        assert book == dict(occupied=occupied, positions=0, equity=8_000_000,
                            payer=10_000_000, initial_gas=True)
        count += 1
    short = _snapshot(positive, cash=7_000_000, payer=9_999_999, sol_micro=100_000_000)
    assert not short['initial_gas'] and short['equity'] == Fraction(79_999_999, 10)
    count += 1
    marked = _snapshot(positive, cash=6_000_000, payer=10_000_000,
                       sol_micro=100_000_000, marked_lots=(1_000_000,))
    assert marked['positions'] == 1 and marked['equity'] == 8_000_000
    count += 1
    return count
