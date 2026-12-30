"""Exact post-hoc explanation. No trading or state changes."""
from fractions import Fraction as F
from decimal import Decimal as D, localcontext
from pathlib import Path
import json

P=Path(__file__).resolve().parent


def explain_position(row,book):
    assert row['market']==book['market']
    if row['status']!='closed':
        assert row['pnl'] is None
        return None
    qty=F(row['quantity'])
    assert qty==F(row['sold'])>0 and F(row['residual'])==0
    ask,best=F(book['earlier_ask']),F(book['later_bid'])
    gross=F(row['gross'])
    initial=F(row['entry_gross'])
    assert initial==qty*ask
    move=qty*(best-ask)
    concession=qty*best-gross
    fees=F(row['entry_fee'])+F(row['fee'])
    buy_round=F(row['entry_cost'])-initial-F(row['entry_fee'])
    sell_round=gross-F(row['fee'])-F(row['proceeds'])
    assert F(0)<=concession<=qty*best/100
    assert F(row['worst_bid'])*100>=99*best
    assert 0<=buy_round<F(1,100) and 0<=sell_round<F(1,100)
    net=move-concession-fees-buy_round-sell_round
    assert net==F(row['pnl'])==F(row['proceeds'])-F(row['entry_cost'])
    return dict(best_minus_ask=move,depth_concession=concession,fees=fees,
                rounding=buy_round+sell_round,net=net)


def explain(report):
    books={o['market']:o for o in report['observations']}
    for case in report['cases']:
        rows=[explain_position(x,books[x['market']]) for x in case['positions']]
        if case['unpriced_positions'] or not case['paper_entries']:
            yield case,None
            continue
        assert all(rows)
        totals={key:sum(r[key] for r in rows) for key in rows[0]}
        assert totals['net']==F(case['portfolio_pnl_usd'])
        assert totals['net']==totals['best_minus_ask']-totals['depth_concession']-totals['fees']-totals['rounding']
        totals['capital_pct']=100*totals['net']/F(case['capital_usd'])
        totals['debit_pct']=100*totals['net']/F(case['entry_debit_usd'])
        totals['deployed_pct']=100*F(case['entry_debit_usd'])/F(case['capital_usd'])
        yield case,totals


def test():
    row=dict(market='test',quantity='3',sold='3',residual='0',status='closed',
             entry_gross='303',entry_fee='1.818',entry_cost='304.82',gross='298',fee='1.788',
             proceeds='296.21',worst_bid='99',pnl='-8.61')
    book=dict(market='test',earlier_ask='101',later_bid='100')
    a=explain_position(row,book)
    assert a['depth_concession']==2 and a['best_minus_ask']==-3 and a['net']==-F('8.61')
    assert explain_position(dict(row,status='partial',pnl=None,sold='1',residual='2'),book) is None
    try:
        explain_position(dict(row,proceeds='296.22'),book)
    except AssertionError:
        return True
    raise AssertionError('wrong rounding passed')


if __name__=='__main__':
    assert test()
    data=json.loads((P/'Result.json').read_bytes())
    print('Capital USD | allocation pct | fee bps | mode | current result')
    for c,x in explain(data):
        status='No entries' if not c['paper_entries'] else 'Unpriced residual'
        if x is not None:
            with localcontext() as context:
                context.prec=80
                status=' / '.join(f'{key} {D(value.numerator)/D(value.denominator):.6f}' for key,value in x.items())
        print(c['capital_usd'],c['allocation_pct'],c['fee_bps_each_side'],c['mode'],status,sep=' | ')
