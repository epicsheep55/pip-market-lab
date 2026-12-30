"""Check the 2 added ledgers against the existing 28-ledger bounds. No tuning of test cases."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare_v2 import *
from fractions import Fraction as F
def main(mode):
    assert mode in ('save','verify')
    bounds=HERE/'mix/Result.json'
    assert hashed(bounds)=='0ba69d1f4a626ba084e076cc031f3109e6cac0940569d4e868e1895640d850db'
    assert hashed(DIR/'Agreement.json')=='07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5'
    assert hashed(DIR/'Receipt.json')==data(DIR/'Agreement.json')['ledger']
    assert data(DIR/'Receipt.json')['files']['Sales.csv']==hashed(DIR/'Sales.csv')
    by=defaultdict(Counter)
    for t in rows(DIR/'Sales.csv'):
        if t['period']!='later' or t['strategy']=='weekly':continue
        by[t['micro'],t['strategy']][t['symbol']]+=F(t['credit'])-F(t['debit'])
    assert len(by)==8
    checked=[]
    for (fee,key),tokens in by.items():
        original=data(bounds)['tests'][fee]
        z=F(original['weight_zec'])
        net=sum(tokens.values())
        scoring=lambda x:net-x*tokens['ZEC']-(1-x)*tokens['SOL']
        simple=scoring(F(19,20))
        tight=scoring(z)
        checked.append(dict(micro=fee,method=key,first=simple,old_limit=F(original['simple']),
            old_simple_holds=simple<=F(original['simple']),second=tight,old_upper=F(original['upper']),
            old_tight_holds=tight<=F(original['upper'])))
        print(fee,key,round(float(simple),6),round(float(tight),6),checked[-1]['old_simple_holds'],checked[-1]['old_tight_holds'])
    result=dict(method=hashed(DIR/'reuse.py'),bounds=hashed(bounds),support=hashed(DIR/'Agreement.json'),
        checks=checked,all_earlier_upper_bounds_apply=all(c['old_tight_holds'] for c in checked))
    print(keep(DIR/'Extension.json',pack(result),mode=='save'))
if __name__=='__main__':main(*sys.argv[1:])
