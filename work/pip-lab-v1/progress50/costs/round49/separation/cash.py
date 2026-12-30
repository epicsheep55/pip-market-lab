"""Additional equal charge per side allowed by the 10% cash constraint alone."""
from fractions import Fraction
import re


def _money(row, field):
    raw = row.get(field)
    if type(raw) is not str or not re.fullmatch(r'-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?', raw):
        raise ValueError('Expected recorded decimal ' + field)
    return Fraction(raw)


def bound(sales):
    """Use only retained realized net, never the original post-sale cash column."""
    balance = Fraction(8)
    limit = None
    first = previous = ''
    for i, row in enumerate(sales):
        entry = row.get('entry')
        if type(entry) is not str or entry <= previous:
            raise ValueError('Expected distinct entries in increasing UTC order')
        previous = entry
        debit = _money(row, 'debit')
        if debit <= 0:
            raise ValueError('Expected a positive purchase debit')
        # 10*(debit + x) <= balance - 2*i*x.  Both sides of prior
        # retained lots have already incurred the additional charge x.
        ceiling = (balance - 10*debit) / (10 + 2*i)
        if limit is None or ceiling < limit:
            limit, first = ceiling, entry
        balance += _money(row, 'net')
    return dict(cash_limit=limit, cash_entry=first, baseline_ok=limit is None or limit >= 0)


def tests() -> int:
    def lot(day, debit, net='0'):
        return dict(entry=f'2026-01-{day:02d}T01:00Z', debit=debit, net=net,
                    settled='123.45')  # Deliberately unrelated original ledger.

    def fits(rows, charge):
        # Independent forward cash path. Pay each new charge on its own side.
        cash = Fraction(8)
        for r in rows:
            debit = Fraction(r['debit'])
            proceeds = debit + Fraction(r['net'])
            if debit+charge > cash/10:
                return False
            cash -= debit+charge
            cash += proceeds-charge
        return True

    assert bound([]) == dict(cash_limit=None, cash_entry='', baseline_ok=True)
    count = 1
    losses = [lot(i, '.60', '-.50') for i in range(1, 5)]
    examples = [
        # The 62-cent cap is deliberately outside this calculation.
        ([lot(1, '.62')], Fraction(18, 100), 0),
        ([lot(1, '.60'), lot(2, '.56')], Fraction(1, 5), 0),
        ([lot(1, '.50', '.1'), lot(2, '.60')], Fraction(7, 40), 1),
        ([lot(1, '.60'), lot(3, '.60'), lot(7, '.60')], Fraction(1, 7), 2),
        ([lot(2, '.60', '-.15'), lot(7, '.60')], Fraction(37, 240), 1),
        (losses + [lot(5, '.60')], Fraction(0), 4),
        (losses + [lot(5, '.62')], Fraction(-1, 90), 4),
        (losses + [lot(5, '.599999')], Fraction(1, 1_800_000), 4),
        ([lot(1, '.60', '.10'), lot(2, '.57'), lot(3, '.53')], Fraction(1, 5), 0),
    ]
    for rows, expected, index in examples:
        original = [r.copy() for r in rows]
        result = bound(rows)
        assert result == dict(cash_limit=expected, cash_entry=rows[index]['entry'],
                              baseline_ok=expected >= 0)
        assert type(result['cash_limit']) is Fraction and rows == original
        assert fits(rows, expected) and not fits(rows, expected + Fraction(1, 1_000_000))
        assert fits(rows, Fraction(0)) is result['baseline_ok']
        count += 1
    for malformed in ([lot(1, '0')], [lot(1, '.60', '')], [lot(1, '.60', 'NaN')],
                      [lot(1, '.60'), lot(1, '.61')], [lot(2, '.60'), lot(1, '.61')],
                      [dict(entry='2026-01-01T01:00Z', net='0')]):
        try:
            bound(malformed)
        except ValueError:
            count += 1
        else:
            raise AssertionError('Invalid ledger accepted')
    return count
