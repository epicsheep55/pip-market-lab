"""Synthetic checks through the sealed selection and settlement functions."""
from pathlib import Path
import hashlib, json, runpy, sys, math
HERE=Path(__file__).resolve().parent
SEAL='726150cffd3fb23b4659a8cbd92e76597d5ba1f523f5bea3fe1bafca94c9ccff'
PROBE='7924026a2ee23c1fd9ac5b9820c93894628550e81e061f18fe7d1a516392e712'
def pin(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check(condition):
    if not condition:
        raise ValueError('synthetic comparison failed')


def main():
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode)
    manifest=HERE.parent/'Seal.json'
    candidate=HERE.parent/'replay.py'
    p=HERE/'probe.py'
    check(pin(manifest)==SEAL and pin(p)==PROBE)
    check(pin(candidate)==json.loads(manifest.read_bytes())['preflight']['replay.py'])
    s=runpy.run_path(str(p))
    actor=runpy.run_path(str(candidate))
    src=s['archive']()
    D=s['D']
    passed=0
    expected_rejections=0
    challenge={}
    def packed(t,stop):
        t.index=lambda x:x
        t.n=stop
        grid=[]
        for i in range(168,t.n,6):
            features=[src['row']([t.bar(j,k) for k in range(i-168,i)]) for j in range(7)]
            grid.append(json.dumps([i,None,features]))
        t.features='\n'.join(grid).encode()
    for name,t,d,order,m,w in s['rank_cases']():
        packed(t,D+6)
        a,b,actual,ledger,cov=actor['selections'](t,'fabrication',D,D+6)
        check(actual==[s['choice'](src,t,D)])
        check(cov['missing_histories']==m and [z[0] for z in ledger[0][3]]==order)
        check(cov['insufficient_field']==int(m>3))
        check(cov.get('equal',0)==int(bool(order) and ledger[0][3][0][2]*4==ledger[0][3][0][3]))
        passed+=1
        if name=='tie-equality':
            raw=t.features.splitlines()
            for field in (1,2,6,'missing','index'):
                last=json.loads(raw[-1])
                if field=='missing':
                    last[2][0]=None
                elif field=='index':
                    last[0]+=1
                else:
                    last[2][0][field]+=1e-9
                t.features=b'\n'.join(raw[:-1]+[json.dumps(last).encode()])
                try:
                    actor['selections'](t,'fabrication',D,D+6)
                except ValueError:
                    expected_rejections+=1
                else:
                    raise ValueError('cached corruption undetected')
    details=0
    for case in s['STD'],s['HARD']:
        for name,t,stop,requests in s['book_cases'](src):
            if name in ('reopen','censored-reopen'):
                packed(t,stop)
                _,_,requests,*_=actor['selections'](t,'fabrication',D,stop)
            for veto in (False,True):
                expected=s['expected'](src,t,stop,requests,case,veto)
                actual=actor['simulate'](t,D,stop,requests,case,veto)
                for name_ in ['trades','wins','flat','draw','n','hold_sol','net','closed_net','unresolved','without_best','cost_total']:
                    check(actual[name_]==expected[name_])
                lost=expected['unresolved']
                debit=lost['size']+case[2] if lost else 0
                check(actual['unsettled_buy_debit']==debit)
                check(actual['free_cash']==s['START']+expected['closed_net']-debit)
                check(actual['final_without_best']==(None if lost else expected['without_best']))
                check(actual['principal']==sum(x[5] for x in expected['trades']))
                check(actual['fixed']==2*case[2]*expected['n'])
                check(actual['fees']==actual['gross']-expected['closed_net']==actual['fixed']+actual['variable'])
                check(actual['rounded_drift']==expected['cost_total']-actual['fees'])
                if name in ('reopen','censored-reopen'):
                    tag='skip' if veto else 'base'
                    challenge[name+'/'+case[0]+'/'+tag]={k:actual[k] for k in ('net','free_cash','unsettled_buy_debit','n','vetoes')}
                details+=1
    t=s['Tape']().write(0,D+1,s['bar'](31)).write(0,D+25,s['bar'](26))
    obj=actor['simulate'](t,D,D+36,[(D,0,False)],s['STD'],False)
    check(obj['gross']==math.floor(620000*(26/31))-620000)
    check(obj['rounded_drift']==-1)
    return dict(seal=SEAL,probe=PROBE,script=pin(Path(__file__)),candidate=pin(candidate),selection_grids=passed,
                corruptions_rejected=expected_rejections,accounting_paths=details,examples=challenge,
                rounding={'sale_ratio':'26/31','exact_gross':obj['gross'],'drift':obj['rounded_drift']})


if __name__=='__main__':
    print(json.dumps(main(),sort_keys=True,indent=2))

