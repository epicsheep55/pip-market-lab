"""Aggregate public indications separately for each asset and path. No new market reads."""
from pathlib import Path
from collections import Counter
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from prices import (must,ASSETS,INPUT,SCENARIOS,clock,order,encode,raw_json,quote_valid,
                    measure,bounds,positive)
from fetch import guard,digest,now,save
def valid(row,k,pin,previous_pins,opening):
    must(set(row)=={'index','token','pin','previous','start','end','halt','observations'})
    must(row['index']==k and type(row['index'])is int and row['pin']==pin and type(row['halt'])is bool)
    must(row['previous']==(previous_pins[k-1]if k%2 else None))
    marker=HERE/f'Opened-{k:02}.json'
    must(digest(marker)==row['token'])
    m=raw_json(marker.read_bytes())
    start=clock(k)
    must(set(m)=={'pin','at','index'}and m['pin']==pin and m['index']==k and positive(m['at']))
    must(positive(row['start'])and positive(row['end']))
    must(start<=m['at']<=row['start']<=row['end'] and row['start']<start+70000)
    must(row['end']<=now()+3000)
    obs=row['observations']
    must(set(obs)==set(ASSETS))
    last=None;stopped=None
    for a in order(k):
        z=obs[a]
        ops=['later']if k%2 else ['buy','immediate']
        must(set(z)==set(ops))
        buy=(opening or {}).get(a,{}).get('buy',{}) if k%2 else z['buy']
        for leg in ops:
            item=z[leg]
            ok=quote_valid(item)
            x=INPUT if leg=='buy'else buy.get('minimum')
            if not x:
                must(item=={'status':'unpriced'});continue
            if stopped:
                must(item=={'status':stopped});continue
            if item['status']=='overrun':
                must(row['end']>=start+64000)
                stopped='overrun';continue
            must(item['in_qty']==x and row['start']<=item['sent']<=item['got']<=row['end'])
            if last:
                must(item['sent']-last['sent']>=1250 and item['sent']>=last['got'])
            last=item
            must(item['sent']<=start+64000)
            if ok:must(item['got']<=start+70000 and (a!='WSOL'or item['path']=='direct'))
            if item['status']=='denied':stopped='stopped'
    must(row['halt']==(stopped=='stopped'))
    must(row['end']-row['start']<=70000 or (last and last['got']>start+70000))
def previous(pin,hashes):
    must(len(hashes)<=20)
    prior=[];stopped=False
    for i,h in enumerate(hashes):
        art=HERE/f'Part-{i:02}.json'
        marker=HERE/f'Opened-{i:02}.json'
        if h=='missing':
            must(not art.exists())
            if marker.exists():stopped=True
            prior.append(None);continue
        must(not stopped and digest(art)==h)
        row=raw_json(art.read_bytes())
        must(encode(row)==art.read_bytes())
        valid(row,i,pin,hashes,prior[i-1]['observations']if i%2 and prior[i-1]else None)
        if row['halt']:stopped=True
        prior.append(row)
    return prior
def pairs(prior):
    must(len(prior)%2==0)
    out=[]
    for i in range(0,len(prior),2):
        first=(prior[i]or{}).get('observations',{})
        nexts=(prior[i+1]or{}).get('observations',{})
        for name in ASSETS:
            out.append(dict(block=i//2,asset=name,buy=first.get(name,{}).get('buy'),
                            immediate=first.get(name,{}).get('immediate'),later=nexts.get(name,{}).get('later')))
    return out
def proxy(z):
    code=measure(z['buy'],z['immediate'],z['later'])
    cells={}
    if code in ('direct','bridge'):
        for case in SCENARIOS:
            for n in range(2+(code=='bridge')):
                cells[f'{case}_{n}']=bounds(z['immediate']['minimum'],z['later']['minimum'],case,n)
    return dict(asset=z['asset'],block=z['block'],code=code,cells=cells)
def dist(nums):
    if not nums:return dict(total=None,lowest=None,highest=None,positive=0,flat=0,negative=0,after_best_positive=None,remaining=0)
    total=sum(nums)
    pos=max(nums)>0
    return dict(total=total,lowest=min(nums),highest=max(nums),positive=sum(n>0 for n in nums),
                flat=nums.count(0),negative=sum(n<0 for n in nums),
                after_best_positive=total-max(0,max(nums))if len(nums)>int(pos)else None,
                remaining=len(nums)-int(pos))
def cell_summary(values):
    def covers(a,b):
        if a>0 and b>0:return 'both'
        return 'initial'if a>0 else 'later'if b>0 else 'neither'
    return dict(observations=len(values),limits={k:sum(row[k]for row in values)
              for k in ('cap80','cap82','floor95','opening85','illustrative')},
              threshold=values[0]['threshold']if values else None,
              flags=dict(Counter(covers(v['initial'],v['later'])for v in values)),
              initial=dist([v['initial']for v in values]),later=dist([v['later']for v in values]),
              change=dist([v['difference']for v in values]),
              later_positive_and_initial_checks=sum(v['illustrative']and v['later']>0 for v in values))
def series(items):
    paths={}
    for route in ('direct','bridge'):
        used=[z for z in items if z['code']==route]
        cases={f'{case}_{n}':cell_summary([r['cells'][f'{case}_{n}']for r in used])
               for case in SCENARIOS for n in range(2+(route=='bridge'))}
        paths[route]=dict(n=len(used),cases=cases)
    return dict(intended=len(items),ordered_evidence=0,tally=dict(Counter(r['code']for r in items)),paths=paths)
def summarize(rows):
    groups={asset:[q for q in rows if q['asset']==asset]for asset in ASSETS}
    groups['three']=[r for r in rows if r['asset']!='WSOL']
    return {g:{'all':series(z),'first_five':series([r for r in z if r['block']<5]),
               'last_five':series([r for r in z if r['block']>=5])if len(rows)>20 else None}for g,z in groups.items()}
def build(pin,ids):
    guard(pin)
    n=len(ids)
    must(n in (10,20) and now()>clock(n-1)+71000)
    prior=previous(pin,ids)
    flat=pairs(prior)
    out=[proxy(z)for z in flat]
    result=summarize(out)
    must(previous(pin,ids)==prior)
    return dict(pin=pin,inputs=ids,per_start=out,summary=result,scale=10**11)
if __name__=='__main__':
    pin=sys.argv[1];ids=sys.argv[2:]
    article=build(pin,ids)
    print('digest',save(HERE/('Summary-%02d.json'%(len(ids)//2)),article))
    for g,r in article['summary'].items():print(g,r['all']['tally'])
