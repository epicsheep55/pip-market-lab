"""Compare attribution, purchase-level records, counterfactuals and clock boundaries to two independent ledgers."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from limited import *
PINS={'support/Window-check.json':'ed7f94d1e0e6296429878682993a17317a4cb06c8e3893199e072e4b95acd6b8',
      'evidence/round9/blocks/Blocks.csv':'9bf5fd830f6548ea11d50ed78812049223d3c57fb740cd0110ae5169a240d45c',
      'support/Limited.json':'2cdf1bb81a41edeb649ceb35c03fb9bf191fcbc9c6d94a93fbe06902dbf63da8',
      'evidence/round10/calculator/Accounts.csv':'6be476de0e0da8bfec175f19ee0eddaf0f217a434defcc04e33fbf1ca88afb5c',
      'evidence/round10/calculator/Sales.csv':'73ef7e5e7ddab8166e5e4301e157246ff181a66a80d1d53674866d058cf28581'}
def compare():
    for n,h in PINS.items():assert hashed(HERE/n)==h
    validate()
    assert hashed(DIR/'Windows.csv')==data(DIR/'Window-check.json')['output']
    for n,h in data(DIR/'Limited.json')['files'].items():assert hashed(DIR/n)==h
    rows2=lambda f:list(rows(f))
    def grouped(seq,names):
        bag={tuple(y[k]for k in names):y for y in seq}
        assert len(bag)==len(seq)
        return bag
    independent=grouped(rows2(HERE/'evidence/round9/blocks/Blocks.csv'),('period','micro','block'))
    total=0
    for r in rows(DIR/'Windows.csv'):
        j=independent.pop((r['period'],r['micro'],'middle'if r['window']=='between'else r['window']))
        assert j['clock_start']==r['begin']and j['last_exit']==r['end']and j['best_asset']==r['leader']
        assert not any(int(j[k]) for k in ('missing','unresolved','overlap'))
        for own,peer in zip('sales hours gross expenses net wins best omit_sale contribution omit_coin'.split(),
                    'sales elapsed_hours gross expenses net positive best_sale without_best asset_net without_asset'.split(),strict=True):
            assert D(r[own]or 0)==D(j[peer]),(own,r[own],j[peer])
        total+=int(j['sales'])
    assert not independent and total==821
    index=('period','omitted','micro')
    count=0
    truth=grouped(rows2(CHECK/'Accounts.csv'),index)
    for r in rows(DIR/'Limited-accounts.csv'):
        t=truth.pop(tuple(r[k]for k in index))
        for field in 'sales cash no_best no_asset drawdown positive stops passive usual missing unresolved'.split():
            assert D(r[field])==D(t[field])
        assert D(r['gross'])==D(t['expenses'])+D(r['total_net'])
        assert D(r['cost'])==D(t['expenses']) and D(r['best'])==D(t['best_sale'])
        assert D(r['asset_gain'])==D(t['asset_net'])
        assert D(r['total_net'])==D(t['received'])-D(t['paid'])==D(t['cash'])-8
        assert D(r['assets'])==sum(int(t[k+'_sales'])>0 for k in v.TICKERS)
        assert not int(t['missing']) and not int(t['unresolved'])
        count+=1
    assert not truth and count==32
    sales=grouped(rows2(CHECK/'Sales.csv'),(*index,'decision'))
    tx=0
    for r in rows(DIR/'Limited-sales.csv'):
        t=sales.pop(tuple(r[k]for k in (*index,'decision')))
        assert all(r[n]==t[n]for n in COLS[:5])
        assert all(D(r[n])==D(t[n])for n in COLS[5:-1])
        tx+=1
    assert not sales and tx==6126
    return dict(pins=PINS,script=hashed(DIR/'followups.py'),blocks=8,intervening=4,ledger_with_fee_variants=total,
        decisions=32256,overlap_comparisons=72,unavailable_accounts=count,unavailable_sales=tx)
if __name__=='__main__':
    cmd,=sys.argv[1:]
    assert cmd in ('save','verify')
    print(keep(DIR/'Followups.json',pack(compare()),cmd=='save'))
