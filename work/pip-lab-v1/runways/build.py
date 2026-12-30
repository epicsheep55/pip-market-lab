"""Verified summary values, no unaggregated market prices."""
import sys,csv,io
from decimal import Decimal as D
from pathlib import Path
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F.parent/'explore'))
from package import Report,need
def bind(page):
    agree=page.obj(F/'Agreement.json','d7ad517326a98e8d870a9668e4f92808419fda11fecb6426a0de255e077b25c0')
    page.read(F/'agree.py',agree['code'])
    for name,p in [('primary',F/'Cases.csv'),('reference','teams/runway_ledger/Reference.csv')]:
        page.read(p,agree['pins'][name])
    obj=page.obj(F/'Summary.json',agree['pins']['summary'])
    for k,d in obj['pins'].items():page.read(F/k,d)
    for k,d in page.obj(F/'Seal.json')['inputs'].items():page.read(k,d)
    page.read('teams/runway_ledger/Comparison.json','c5125eeb9063a0c76b818b4f713ff6309f0299153cb72c43ac352c08a3cc4ac8')
    sample=page.read('teams/runway_ledger/Primary.csv','dcaa13ad1c329e46d95c047e12584294fcb2464b61da92944703523f1de81f14')
    special=[]
    for v in csv.DictReader(io.StringIO(sample.decode('ascii'))):
        if v['start']in ('1952','1976'):
            special.append([int(v['start']),int(v['first_spending_year']),int(v['final_close']),int(round(D(v['capital'])*100)),int(v['both_cents'])])
    need(special==[[1952,1967,1976,40891996,5092],[1976,1991,2000,40917644,356688]],'example')
    no=[r['all']for k,r in obj['grid'].items()if k.split('|')[-1]=='0']
    need(sum(q['n']for q in no)==13200 and max(q['both']['minmax'][1]for q in no)==340598,'no contributions')
    rows=[]
    for k,v in obj['grid'].items():
        for w,u in v.items():
            cols=[k+'|'+w,u['first'],u['last'],u['n'],u['cap']]
            for f in ('exhaustion','contributions','both'):
                a=u[f];cols.append(a['q']+[a['nulls']]+a['full']+a['minmax'])
                need(len(cols[-1])==9 and all(type(x)is int and 0<=x<=2**53-1 for x in cols[-1]),'case')
            rows.append(cols)
    need(len(rows)==3200,'inputs')
    return dict(rows=rows,special=special)
if __name__=='__main__':Report(F,'IncomePaths',bind).run(sys.argv[1:])
