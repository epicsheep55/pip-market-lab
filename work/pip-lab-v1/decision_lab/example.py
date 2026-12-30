"""Fictitious candles for the third-screen layout. No service calls or input files."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from readouts import *
from measured import compact,CLOCKS
sys.path.insert(0,str(LAB/'next_six'))
from ledger import Bar,aggregate,MARKETS

def make_fake(tape,absent=None):
    s,a,w,b=aggregate(tape,missing=absent)
    def text(rows):return [{k:str(v) for k,v in r.items()}for r in rows]
    return compact(s,text(a),text(w),text(b))

def sample():
    base=lambda:{k:[Bar(100,100,100,100)]*141 for k in MARKETS+['SOL']}
    require(make_fake({}, {'ABC':'absent'})=={'available':False},'hold missing')
    p=base()
    p.pop('SOL')
    v=make_fake(p,{'SOL':'absent'})
    for g in v['cases'].values():
        require(g['controls']['SOL'] is None and g['controls']['Separate']['sales']==0,'flat')
        require(g['maximum']<0 and g['positive']==0,'cost on flat')
    q=base()
    for j in range(6):
        for key in MARKETS[:[7,0,5,11,9,12][j]]:
            q[key][CLOCKS[j]-1]=Bar(100,101,99,101)
    q['ADA'][21]=Bar(100,107,100,107)
    q['ADA'][23]=Bar(84,85,83,84)
    q['ATOM'][22]=Bar(100,101,81,100)
    q['BNB'][24]=Bar(100,106,96,105)
    q['BNB'][26]=Bar(103,105,99,105)
    q['SOL'][140]=Bar(101,101,101,101)
    v=make_fake(q)
    p=v['cases']['standard']
    require(p['positive']>0 and p['decisions'][0]['exits']['Separate']['ADA'][1]=='gap','gap')
    require(p['decisions'][1]['selected']==[],'skip')
    require(p['decisions'][0]['net']['Separate']!=p['decisions'][0]['net']['Fixed'],'different')
    return v
if __name__=='__main__':print('examples',len(sample()['cases']))
