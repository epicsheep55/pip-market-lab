"""Render the 24 settled-rate periods from the verified proxy ledgers."""
from replay import ROOT
import json


def render():
    ledger = json.loads((ROOT / 'Monthly.json').read_text('utf-8'))
    cases = ledger['cases']
    text = [
        '# BTC funding by month',
        '',
        '[Study and limits](README.md) · [Detailed ledgers](Monthly.json) · [Spot and cash estimates](Summary.json)',
        '',
        'Each row is a complete UTC month. All dollar balances start with the same hypothetical $40,000 and continue across years. The ceiling omits every debit and fee. Base and stress include 0.10% and 0.30% on each of four monthly leg transactions. Price changes cancel by assumption. These are funding calculations, with no actual fills or income.',
        '',
        'The last two columns track a separate base account. It distributes only positive excess above $40,000, up to $4,000 per month. Every shortfall carries forward in the balance. Figures round independently.',
        '',
        '| Month | Debits / events | Ceiling balance | Base gain | Base balance | Stress gain | Stress balance | Paid | Left after payment |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for i,(ym,info) in enumerate(ledger['calendar'].items()):
        b, h, top = [cases[k][i] for k in ('base','stress','ceiling')]
        assert all(x['month'] == ym for x in (b,h,top))
        vals = [top['end'],b['gain'],b['end'],h['gain'],h['end'],b['paid'],b['after_payment']]
        text.append(f"| {ym} | {info['negative']} / {info['events']} | " + ' | '.join(f'{v:,.2f}' for v in vals) + ' |')
    text.extend(['', 'Derived historical calculations from [Binance Vision](https://data.binance.vision/) under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).',''])
    return '\n'.join(text)


if __name__ == '__main__':
    (ROOT / 'Monthly.md').write_text(render(), encoding='utf-8')
