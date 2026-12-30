"""Describe coverage and cost components after the unmodified comparison."""
from fractions import Fraction as F
from pathlib import Path
import json

P=Path(__file__).resolve().parent


def exact(amount):
    sign='-' if amount<0 else ''
    q=abs(F(amount))
    for digits in range(65):
        if q.denominator==1:
            text=str(q.numerator).zfill(digits+1)
            return sign+(text if digits==0 else text[:-digits]+'.'+text[-digits:])
        q*=10
    raise ValueError('non-decimal amount')


def compare(row,case,terms,book):
    assert row['market']==book['market']==terms['market']
    assert F(case['capital_usd'])==terms['capital'] and case['fee_bps_each_side']==terms['fee_bps']
    assert F(row['quantity'])==F(terms['depth_required']) and row['entry_cost']==terms['debit']
    out=dict(market=book['market'],fee_bps=terms['fee_bps'],paper_status=row['status'],
             need_units=terms['depth_required'],break_even_bid_usd=terms['minimum_bid'],
             later_units=None,short_units=None,later_bid_minus_threshold_usd=None,
             depth_covers=None,price_covers=None,settled_breakdown_usd=None)
    if book['pair_issue']:
        assert row['status']=='open' and row['pnl'] is None
        return out
    quantity=F(row['quantity'])
    depth=F(book['later_bid_size'])
    delta=F(book['later_bid'])-F(terms['minimum_bid'])
    out.update(later_units=book['later_bid_size'],short_units=exact(max(0,quantity-depth)),
               later_bid_minus_threshold_usd=exact(delta),depth_covers=depth>=quantity,price_covers=delta>=0)
    if row['status']!='closed':
        assert row['exit_proceeds'] is None and row['pnl'] is None
        return out
    assert depth>=quantity and (delta>=0)==(F(row['pnl'])>=0)
    buy=F(book['earlier_ask'])*quantity
    sell=F(book['later_bid'])*quantity
    fee=F(terms['fee_bps'],10000)
    fees=fee*(buy+sell)
    rounding=F(row['entry_cost'])-buy*(1+fee)+sell*(1-fee)-F(row['exit_proceeds'])
    assert 0<=rounding<F(2,100)
    assert sell-buy-fees-rounding==F(row['pnl'])
    out['settled_breakdown_usd']=dict(gross_difference=exact(sell-buy),
            total_modeled_fees=exact(fees),adverse_cent_rounding=exact(rounding),
            net_difference=row['pnl'])
    return out


def explain(report,thresholds):
    assert report['orders']==0 and report['research_only'] and thresholds['observed_exits_used']==0
    terms={(x['fee_bps'],x['market']):x for x in thresholds['thresholds'] if x['capital']==40000}
    books={b['market']:b for b in report['observations']}
    rows=[compare(x,c,terms[c['fee_bps_each_side'],x['market']],books[x['market']])
          for c in report['cases'] if F(c['capital_usd'])==40000 for x in c['positions']]
    assert len(rows)==6
    return dict(research_only=True,orders=0,alternative_capital_usd='40000.00',
                role='explanation only',comparisons=rows)


def check():
    # A one-unit lot at 100 costs 100.60. A 101 bid yields 100.39.
    terms=dict(market='ETH-USD',capital=40000,fee_bps=60,depth_required='1',debit='100.60',
               minimum_bid='101.21')
    case=dict(capital_usd='40000.00',fee_bps_each_side=60)
    row=dict(market='ETH-USD',quantity='1',entry_cost='100.60',pnl='-0.21',
             status='closed',exit_proceeds='100.39')
    book=dict(market='ETH-USD',earlier_ask='100',later_bid='101',
              later_bid_size='1',pair_issue=None)
    c=compare(row,case,terms,book)
    assert c['depth_covers'] and not c['price_covers']
    assert c['settled_breakdown_usd']['adverse_cent_rounding']=='0.004'
    held=dict(row,pnl=None,exit_proceeds=None,status='open')
    shallow=compare(held,case,terms,dict(book,later_bid='102',later_bid_size='0.9'))
    assert not shallow['depth_covers'] and shallow['price_covers']
    assert shallow['short_units']=='0.1' and shallow['settled_breakdown_usd'] is None
    assert compare(held,case,terms,dict(book,pair_issue='gap'))['depth_covers'] is None
    return True


def result():
    assert check()
    return explain(json.loads((P/'Result.json').read_bytes()),
                   json.loads((P/'stop_gap/Thresholds.json').read_bytes()))


if __name__=='__main__':
    print(json.dumps(result(),sort_keys=True,allow_nan=False))
