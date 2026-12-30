"""Research-only population of the frozen daily cost anchor, no network, orders or account code.
Run without arguments to verify and seal the evaluator. Then --calculate reads the archived bars.
"""
from hashlib import sha256
from datetime import timedelta
from fractions import Fraction
import json,sys
from cost_grid import D,DOC,INPUT,BEGIN,NAMES,BLOCK,proof,hours,require,check_design
from cost_math import grid,MODELS,UNIT
from cost_scores import score
from cost_tests import tests

def canonical(obj):
    return (json.dumps(obj,default=str,sort_keys=True,separators=(',',':'))+'\n').encode('utf-8')

def digest(data):
    return sha256(data).hexdigest()

def save(name,obj):
    path=D/name
    data=canonical(obj)
    if path.exists():
        require(path.read_bytes()==data,'refuse overwrite '+name)
    else:
        with path.open('xb')as f:
            f.write(data)
    return digest(data)

def lock():
    check_design()
    files=['cost_grid.py','cost_math.py','cost_scores.py','cost_tests.py','cost_anchor.py']
    obj={'plan':DOC,'input_dictionary':INPUT,'files':{f:digest((D/f).read_bytes()) for f in files},
         'synthetic_checks':tests()}
    return obj

def panel_grid(panel,syms,refs,seen):
    cells=[]
    for sym in syms:
        tape=hours(sym,60 if panel=='mixed' else 5,refs,seen)
        for b in range(18):
            bars=tape[b*BLOCK:(b+1)*BLOCK]
            missing=[i for i,z in enumerate(bars)if z is None]
            c={'symbol':sym,'block':b,'at':(BEGIN+timedelta(hours=b*BLOCK)).isoformat(),'missing':missing}
            if not missing:
                c.update(grid(bars))
            cells.append(c)
        del tape
    return cells

def calculate(seal):
    refs=proof()
    seen={}
    out={'plan':DOC,'code_receipt':seal,'panels':{},
         'metric':'Mean signed differences in exact quote micros per supported asset-block. paid_sum is across independent examples and never one funded portfolio.'}
    for panel,syms in NAMES.items():
        cells=panel_grid(panel,syms,refs,seen)
        result=score(cells,syms)
        result['ledger']=save('cost-'+panel+'.json',{
          'seal':seal,'plan':DOC,
          'units':'Native prices x 10^18. Gains in 1/100000 quote micro. Day index 0 is immediate. No trade is null.',
          'sales_columns':['hour','type','mark','proceeds_micro','hour_open','native_minute_of_mark'],
          'rows':cells})
        out['panels'][panel]=result
        del cells
    require(set(seen)==set(refs),'coverage')
    out['archives']=len(seen)
    out['rows_verified']=sum(seen.values())
    out['passed']=all(x['pass_test']for x in out['panels'].values())
    print('result sha256',save('cost-results.json',out))
    print('sources',len(seen),sum(seen.values()),'pass',out['passed'])
    for panel,r in out['panels'].items():
        print(panel,'gates',r['gates'])
        for m,v in r['whole'].items():
            print(m,v['n'],v['triggered'],v['wins'],v['exits'],v['entry_above'],
                  {x:round(float(y),6)for x,y in v['delta_mean'].items()})

if __name__=='__main__':
    receipt=lock()
    if sys.argv[1:]==['--calculate']:
        sealfile=(D/'cost-source.json').read_bytes()
        require(sealfile==canonical(receipt),'source changed after seal')
        calculate(digest(sealfile))
    else:
        require(len(sys.argv)==1,'unexpected arguments')
        print('evaluator',save('cost-source.json',receipt),receipt)
