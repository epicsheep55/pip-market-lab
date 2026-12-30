"""Fixed follow-ups to recorded market reviews, excluding any actual orders or names."""
from pathlib import Path
from collections import Counter,defaultdict
import json,time,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'visits'))
import review as r
VISIT='44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d'
PLAN='d784f3abbfecadccc7f8887acaed71b4d8104323563520624c9f8a716546f003'
def digest_inputs():
    r.strict(r.sha((HERE/'Plan.md').read_bytes())==PLAN)
    d=(r.HERE/'Design.json').read_bytes()
    r.strict(r.sha(d)==VISIT and r.enc(r.decode(d)['plan'])==r.enc(r.design()))
    return dict(scope=PLAN,visit=VISIT,code={n:r.sha((HERE/n).read_bytes())for n in ['measure.py','test_measure.py']})
def save(path,body):
    r.strict(path.parent==HERE and path==path.resolve() and not path.is_symlink())
    data=r.enc(body)+b'\n'
    if not path.exists():
        with path.open('xb')as f:f.write(data)
    r.strict(path.read_bytes()==data)
    return r.sha(data)
def subsequent(a,b):
    return a['at']<b['at']and b['cycle']>a['cycle'] and 300<=b['cur']['observed_at']-a['cur']['observed_at']<=600
def series(row,next_rows):
    valid=[q for q in next_rows if row['at']<q['at']<=row['at']+1200 and q['pool']==row['pool']and row['cycle']<q['cycle']]
    earlier=[q for q in valid if subsequent(row,q)]
    later=[q for q in valid if earlier and subsequent(earlier[0],q)]
    alternate=any(subsequent(q,v)for q in earlier for v in valid)
    vals=dict(reappeared=int(bool(valid)),first_available=int(bool(earlier)),strict_chain=int(bool(later)),any_chain=int(alternate))
    if later:
        q=later[0];y=q['yes']
        vals.update(other_mandatory=int(r.MINIMUM-{'DEV_WATCHER'}<=y),all_history=int(set(r.WAIT)<=y),
                    actual_pattern=int(len(y)>=10 and r.MINIMUM<=y),veto_return=int(not set(r.VETOES)<=y),
                    approval=int(q['approved']))
    return vals
def strong(row):return len(row['yes'])>=7 and r.MINIMUM-{'DEV_WATCHER'}<=row['yes']
def count(rows,until):
    ordered=sorted(rows,key=lambda t:(t['at'],t['cycle']))
    out={'focus':Counter(),'others':Counter()}
    keys=('starts','overlap','reappeared','first_available','strict_chain','any_chain','other_mandatory','all_history','actual_pattern','veto_return','approval')
    pools={k:set()for k in out};next_at={}
    for i,q in enumerate(ordered):
        if q['at']>=until-1200:break
        k='focus'if strong(q)else'others'
        if q['at']<next_at.get(q['pool'],0):
            out[k]['overlap']+=1;continue
        next_at[q['pool']]=q['at']+1200
        out[k]['starts']+=1
        pools[k].add(q['pool'])
        out[k].update(series(q,ordered[i+1:]))
    return {k:dict({label:g[label]for label in keys},pools=len(pools[k]))for k,g in out.items()}
def summarize(rows,a,b):
    dup=Counter((x['cycle'],x['pool'][0])for x in rows)
    prior=defaultdict(list);accepted=[];rejected=0
    for v in sorted(rows,key=lambda t:(t['at'],t['cycle'])):
        if dup[v['cycle'],v['pool'][0]]!=1:continue
        saved=prior[v['pool']]
        if v['market']and a<=v['at']<b:
            if r.observe(v,saved)['history_consistent']and r.num(v['cur']['observed_at']):accepted.append(v)
            else:rejected+=1
        saved.append(v['observed'])
    g=count(accepted,b)
    return dict(g,checked=len(accepted),unverified_or_no_time=rejected,extra_slots=g['focus']['starts']*2)
def main():
    lock=HERE/'Code.json'
    if sys.argv[1:]==['freeze']:
        r.strict(not lock.exists()and time.time()<r.INTERVALS[1][1])
        print(save(lock,dict(files=digest_inputs(),at=time.time())))
        return
    target,pin,source=sys.argv[1:]
    r.strict(target in('1','2','3','4')and r.sha(lock.read_bytes())==pin and r.decode(lock.read_bytes())['files']==digest_inputs())
    earlier=(r.HERE/f'window-{target}.json').read_bytes()
    r.strict(r.sha(earlier)==source)
    ref=r.decode(earlier)['summary']
    a,b=r.INTERVALS[int(target)]
    rows,bad=r.source(a,b)
    checked=r.aggregate(rows,bad,a,b)
    r.strict(ref['start']==a and ref['end']==b and all(checked[k]==ref[k]for k in ('seven','all','mandatory_except_holder')))
    out=summarize(rows,a,b)
    r.strict(out['checked']+out['unverified_or_no_time']==ref['all']['rows'])
    data=dict(source=source,pin=pin,period=int(target),out=out)
    print('return',target,save(HERE/f'block-{target}.json',data),out)
if __name__=='__main__':main()
