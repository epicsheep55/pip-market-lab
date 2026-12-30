"""Independent arbitration of a closed cooldown prefix. Reads only the sealed result."""
from pathlib import Path
import importlib.util,hashlib,sys,math,json
from collections import Counter
from fractions import Fraction as Q

HERE=Path(__file__).resolve().parent
REF=HERE.parents[1]/'director/repeats_exact.py'
REFHASH='a1f20035167053b6957e6a114eaf582cee30c5dc3a0340e519dc8964cd21544b'
CODE='f3c8909a8ab3e9084a668f41f1aeeb8f71d4cde2212eef0678fa491e65ddd5d6'

def check(cond,why):
    if not cond:raise ValueError(why)
def sha(p):
    check(p.resolve()==p,'source');return hashlib.sha256(p.read_bytes()).hexdigest()

def get():
    check(sha(REF)==REFHASH and sha(HERE/'sealed.json')==CODE,'changed source')
    spec=importlib.util.spec_from_file_location('repeat_reference',REF)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=mod
    spec.loader.exec_module(mod)
    mod.verify_protocol()
    return mod

def arbitration(obj,ref):
    counts=Counter()
    def eq(name,v,w):
        if type(w)is Q:w=float(w)
        check(v==w,name)
        counts[name]+=1
    eq('team order',obj['teams'],ref.ORDER)
    def pack(leaders):
        if set(leaders)!=set(ref.ORDER):return False
        def cast(x):
            if x is None:return None
            raw=None if x['later_bid'] is None else 100*(Q(str(x['later_bid']))/Q(str(x['ask']))-1)
            return ref.Pick(x['base'],x['quote'],raw)
        return tuple(cast(leaders[k])for k in ref.ORDER)
    panel={j:pack(p)for j,p in obj['history']}
    check(sorted(panel)==list(range(7,obj['last']+1)),'history count')
    check(len(panel)==len(obj['history']),'duplicate start')
    selected,reasons,switches=ref.resolve(panel,obj['last'])
    simplified={j:'invalid_context' if v=='invalid_history' else v for j,v in reasons.items()}
    eq('statuses',{row['start']:row['state'] for row in obj['outcomes']},simplified)
    eq('statuses',len(obj['outcomes']),len(simplified))
    swaps=[(row['start'],p['category'],p['base']) for row in obj['outcomes'] for p in row['rows'] if p['quote_switch']]
    eq('currency switches',swaps,switches)
    by={row['start']:row for row in obj['outcomes']}
    tags=set()
    for j,g in by.items():
        if g['state']=='invalid_context':continue
        ordered=[(team,x) for team,x in zip(ref.ORDER,panel[j]) if x is not None]
        eq('leader count',len(g['rows']),len(ordered))
        for p,(team,x) in zip(g['rows'],ordered):
            seen=[d for d in (1,2) if next((s for s,t in zip(panel[j-d],ref.ORDER)if team==t),None)
                         and panel[j-d][ref.ORDER.index(team)].base==x.base]
            eq('pair',(p['category'],p['base'],p['quote']),(team,x.base,x.quote))
            eq('history',p['distance'],seen);eq('history',p['repeat'],bool(seen))
            tags.add((j,team,x.base))
    r=ref.summarize(selected);model=obj['analysis'];s=model['total']
    fields={'matched':'populated','original':'original','with_cooldown':'skip','change':'effect',
        'expected':'baseline','less_uniform':'relative','fresh_less_repeat':'fresh_minus_repeat',
        'without_best':'best_dropped','improved':'positive','ties':'ties'}
    for v,k in fields.items():eq('summary',s[v],r[k])
    eq('halves',model['halves'][0]['change'],r['half1'])
    eq('halves',model['halves'][1]['change'],r['half2'])
    eq('omissions',sorted(s['omit_base']),sorted(r['base_muted']))
    for b,v in r['base_muted'].items():eq('omissions',s['omit_base'][b]['without'],v)
    for k,i in [('avoided','negative'),('missed','positive'),('ties','zero')]:
        eq('gains',s['observations'].get('repeat_'+i,0),r['repeated'][k])
    records=model['records']
    eq('ordered starts',[u['start'] for u in records],[e.start for e in selected])
    terms=[]
    for u,e in zip(records,selected):
        met=e.metrics()
        for v,k in [('weight_denominator','k'),('skipped','m'),('original','original'),('with_cooldown','skip'),
                    ('change','effect'),('uniform','baseline'),('fresh_less_repeat','mix')]:
            eq('per start',u[v],met[k])
        eq('record lines',len(u['leaders']),len(e.rows))
        for leader,x,b in zip(u['leaders'],e.rows,e.repeated):
            eq('record lines',leader['net'],x.net())
            eq('record lines',leader['base'],x.base)
            eq('record lines',leader['repeat'],b)
        terms.append(dict(start=e.start,fixed=float(met['expense']),movement=float(met['price']),
            relative=float(met['relative']),weight=float(met['mix_weight'])))
    z=r['control']
    control=None
    if z is not None:
        for k in ('at_least','draws'):
            eq('draws',model['random']['trials' if k=='draws' else k],z[k])
        eq('expectation',s['expected'],z['expected'])
        control=dict(ways=str(z['ways']),variance=float(z['variance']),exact_at_least=z['exact_at_least'],
                     average=float(z['expected']),model_at_least=z['at_least'],trials=z['draws'])
    else:eq('draws',model['random'],None)
    return dict(checks=sum(counts.values()),by_name=dict(counts),fixed=asfloat(r['expense']),movement=asfloat(r['price']),
                control=control,terms=terms,tags=len(tags),reference=REFHASH,sample=obj['last'])
def asfloat(v):
    return float(v) if v is not None else None
def publish(n):
    import repeats as q
    q.verify();check(9<=n<=60 and q.time.time()>q.c.at(n-1)+1100,'not yet available')
    p=q.D/f'repeats-{n:02d}.json';check(p.resolve()==p,'input')
    result=q.c.uns(p.read_bytes())
    check(result['last']==n and result['code']==CODE,'archive')
    validated=arbitration(result,get())
    validated.update(sha=sha(p),check_code=sha(Path(__file__).resolve()))
    dst=q.D/f'verification-{n:02d}.json';code=q.c.dump(validated)
    check(dst.resolve()==dst,'destination')
    if dst.exists():check(dst.read_bytes()==code,'previous verification')
    else:q.c.write(dst,code)
    print('Verified',validated['checks'],'fields, fixed allowance and movement',validated['fixed'],validated['movement'],validated['control'])
def synthetic():
    from repeat_math import tag,evaluate
    from test_repeats import item
    import copy
    ref=get()
    ref.fixtures()
    j=ref.ORDER
    def pack(*rows):return {k:(rows[idx]if idx<len(rows)else None)for idx,k in enumerate(j)}
    def create(v):
        history=[(7+i,inputs)for i,inputs in enumerate(v)]
        g=tag(history,j);a=evaluate(g)
        return dict(teams=j,history=history,last=history[-1][0],analysis=a,outcomes=g)
    a=item('A');b=item('B',110);c=item('C',95)
    f=pack();warn=pack();warn.pop(j[1])
    mix=create([pack(a),pack(item('A',85,q='USDC')),pack(a,b,c),pack(item('A',None),c,b),pack(b,c),f,warn,
        f,pack(c),pack(a,b,c),pack(a,b,c),pack(c,b),pack(c,b),pack(c,b)])
    print('empty',arbitration(create([f,f,f]),ref)['checks'])
    result=arbitration(mix,ref)
    print('mixed',result['checks'],result['control'])
    for label,path in [('statuses',('outcomes',0,'state')),('summary',('analysis','total','original')),
            ('record lines',('analysis','records',0,'leaders',0,'net')),('draws',('analysis','random','at_least'))]:
        g=copy.deepcopy(mix)
        v=g
        for k in path[:-1]:v=v[k]
        v[path[-1]]=None
        try:arbitration(g,ref)
        except ValueError as err:check(str(err)==label,'wrong check')
        else:raise RuntimeError('mismatch missed')
    print('4 interventions detected')
if __name__=='__main__':
    if sys.argv[1]=='synthetic':synthetic()
    else:publish(int(sys.argv[1]))
