"""Price and coverage calculations for manually released public observation pairs."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from fractions import Fraction as F
from statistics import mean
from pathlib import Path
import csv,io,json,hashlib,sys
import reconcile as verify
from reconcile import check,MARKS,STYLES,P,D,LABELS,reservations
def avg(values):
    return mean(values)if values else None
def scaled(n,scale=1):
    return None if n is None else round(float(n/scale),10)
def when(t):
    return datetime.fromtimestamp(t,tz=timezone.utc).strftime('%H:%M:%S')if t else None
def amount(k):
    if k is None:return None
    return F(k)
def loads(path):return json.loads(path.read_bytes())
def route_detail(path,entry=False):
    if not path['available']:
        return dict(why=' · '.join(v for v in [path.get('pool'),path['reason']]if v))
    out=dict(atoms=path['atoms'],cost_bp=scaled(amount(path['drag_bps'])),mark=scaled(amount(path['reference'])),
         fees=[dict(pool=x['pool'],coin=x['src'],gross=x['gross'],net=x['net'],out=x['received'],
             price_drag_bp=scaled(amount(x['net_drag_bps'])))for x in path['legs']])
    if not entry:
        out.update(change_bp=scaled(amount(path['difference_bps'])),
            net={key:scaled(amount(v))for key,v in path['after_costs'].items()})
    return out
def grid(n,checkup,folder):
    planned=loads(folder/'capture-lock.json')['due']
    slices=[];h=0;terms={}
    for i in range(1,n+1):
        score=loads(folder/'scores'/(str(i)+'.json'))
        if not terms:terms=score['terms']
        check(terms==score['terms'])
        x,y=[loads(folder/'normalized'/(str(i)+s+'.json'))for s in ('a','b')]
        frame=dict(start=i,t0=when(planned[str(i)+'a']),t1=when(planned[str(i)+'b']),
            opening=when(x['clock']),closing=when(y['clock']),elapsed=score['elapsed'],entries=[])

        for r in score['readings']:
            record=dict(style=r['style'],asset=r['asset'])
            checked=checkup['observations'][h];h+=1
            check((r['style'],r['asset'],i)==(checked['style'],checked['asset'],checked['start']))
            for name in MARKS.values():
                item=route_detail(r[name],entry=name=='buy')
                check(checked[name]==item.get('atoms'))
                record[name]=item
            frame['entries'].append(record)
        slices.append(frame)
    check(h==6*n)
    return slices,terms
def overview(views,model,phase,fees):
    n=len(views)
    pairs=[];moves=[];per_slot=[];paired_by=[];by_market=defaultdict(list)
    tally=Counter({'missing':0,'positive':0,'zero':0,'direct':0,'bridge':0,'ties':0})
    for frame in views:
        changes=[];diff=[];together=defaultdict(dict)
        for rec in frame['entries']:
            z=rec[phase]
            k=rec['asset']+'-'+rec['style']
            by_market[k]
            if 'atoms'not in z:
                tally['missing']+=1
                continue
            # Convert one micro-USDC into 1/10000 of a US cent.
            net=(F(z['atoms'])-fees)/10000
            check(abs(z['net'][model]-float(net))<1e-8)
            together[rec['asset']][rec['style']]=net
            tally['positive']+=net>0
            tally['zero']+=net==0
            moves.append(net);changes.append(net);by_market[k].append(net)
        if changes:per_slot.append(avg(changes))
        for paths in together.values():
            if len(paths)!=2:continue
            gap=paths['bridge']-paths['direct']
            pairs.append(gap);diff.append(gap)
            tally['direct'if gap<0 else 'bridge'if gap>0 else 'ties']+=1
        if diff:paired_by.append(avg(diff))
    check(len(moves)+tally['missing']==6*n and len(pairs)<=3*n)

    check(sum(tally[k]for k in ('direct','bridge','ties'))==len(pairs))
    return dict(tally,priced=len(moves),opportunities=6*n,windows=len(per_slot),all_mean=scaled(avg(moves)),
       mean=scaled(avg(per_slot)),paired=len(pairs),pair_limit=3*n,mean_gap=scaled(avg(paired_by)),
       paired_windows=len(paired_by),markets={k:dict(mean=scaled(avg(v)),priced=len(v))for k,v in by_market.items()})
def summary(n,folder=D):
    checked=verify.verify(n,folder)
    views,terms=grid(n,checked,folder)
    data={}
    for model,x in terms.items():
        must=F(x['entry_micros'])+F(x['fee_micros'])
        data[model]=dict(deposits=x['deposits'],locked=scaled(F(x['lock_micros']),10000),
                entry=scaled(F(x['entry_micros']),10**6),above=not x['within'],min_atoms=x['break_even'],
                fee=scaled(F(x['fee_micros'])*2,10000))
        for phase in ('immediate','delayed'):
            data[model][phase]=overview(views,model,phase,must)
            official=checked['coverage']['immediate'if phase=='immediate'else 'timed']
            review=data[model][phase]
            check(review['paired']==official['both'])
            check(review['priced']==official['both']*2+official['direct_only']+official['via_only'])
    return dict(n=n,principal=P,rent=checked['rent'],verified=checked['verification'],
        observations=views,models=data,coverage=checked['coverage'])
def csvbytes(dataset):
    stream=io.StringIO(newline='')
    w=csv.writer(stream)
    contexts=('standard','reuse','one','two')
    w.writerow(['start','scheduled_utc','first_bank_utc','second_bank_utc','chain_elapsed_s','coin','path',
        'entry_token_atoms','entry_failure','entry_drag_bps','when','sale_usdc_micros','sale_failure','sale_drag_bps',
        'gross_change_bps',*(c+'_net_cents'for c in contexts)])

    for s in dataset['observations']:
        for r in s['entries']:
            b=r['buy']
            for phase in ('immediate','delayed'):
                t=r[phase]
                w.writerow([s['start'],s['t0'],s['opening'],s['closing'],s['elapsed'],r['asset'],r['style'],
                    b.get('atoms'),b.get('why'),b.get('cost_bp'),phase,t.get('atoms'),t.get('why'),
                    t.get('cost_bp'),t.get('change_bp'),*(t.get('net',{}).get(k)for k in contexts)])
    check(stream.getvalue().count('\n')==dataset['n']*12+1)
    return stream.getvalue().encode('utf8')
def report(d):
    print('starts',d['n'],'deposit',d['rent'],'cents per start')
    for key,v in d['models'].items():
        print(key,v['min_atoms'],v['above'],[(v[k]['priced'],v[k]['positive'],v[k]['mean'])for k in ('immediate','delayed')])
    w=d['models']['standard']['delayed']
    print('timed',w['paired'],w['bridge'],w['direct'],w['ties'],'mean difference',w['mean_gap'])
if __name__=='__main__':
    x=summary(int(sys.argv[1]))
    report(x)
    print(len(csvbytes(x)))
