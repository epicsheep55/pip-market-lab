"""Signed PIP-470 contrasts on the single accepted PIP-464 table."""
from pathlib import Path
from fractions import Fraction as Q
import runpy,sys

HERE=Path(__file__).resolve().parent
a=runpy.run_path(str(HERE/'agree.py'))
e=runpy.run_path(str(HERE/'effects.py'))
exact=e['exact']

def contrast(create=False):
    receipt,data=a['compare']()
    assert receipt=='25e4f1f8bbd04bcdcb528f83896e6827d6711aeeff094ee59815e9cecf4b5e9f'
    cases=[]
    for w in ('full','restart'):
        for m in ('0','200'):
            matching=[data[w,s,x,m] for s in a['FEEDS'] for x in a['FEEDS']]
            cash=[Q(r['cash']) for r in matching]
            diff=e['effects'](*cash)
            signs={}
            for name in ('signal','execution'):
                v=[diff[name+'_'+feed] for feed in ('k','b')]
                signs[name]=[e['direction'](z) for z in v]
                signs[name+'_reversal']=v[0]*v[1]<0
                signs[name+'_tie']=0 in v
            for benchmark in ('start','control','passive','no_asset'):
                if benchmark=='no_asset':
                    vals=[Q(r['no_asset'])-8 for r in matching]
                else:
                    vals=[value-(8 if benchmark=='start' else Q(r[benchmark])) for value,r in zip(cash,matching,strict=True)]
                signs[benchmark]=[e['direction'](x) for x in vals]
            cases.append(dict(window=w,micro=m,changes_usd={k:exact(v) for k,v in diff.items()},signs=signs))
    doc=dict(study='PIP-470',agreement=receipt,order=['KK','KB','BK','BB'],
        letters='Signal first. Execution second. K is KuCoin, B is Binance.',
        signed='KuCoin minus Binance. Averages give equal weight to each fixed opposite source.',
        benchmark='control is the daily selector, passive is SOL, no_asset deducts the strongest positive coin from cash before comparison with $8',
        conditional_order=['other feed held at KuCoin','other feed held at Binance'],
        cases=cases,missing=0,unresolved=0,fresh_sales=0,decision='HOLD')
    return a['save']('Effects.json',doc,create),doc

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--seal'])
    h,x=contrast(bool(sys.argv[1:]))
    print(h)
    for case in x['cases']:
        print(case)
