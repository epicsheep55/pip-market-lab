"""Opening slice of the same public day. No downloads, executable orders or wallet inputs."""
import sys,csv,io,zipfile,json
from collections import Counter
from pathlib import Path
HERE=Path(__file__).resolve().parent
ORIGINAL=HERE.parent/'pump_trial'
PREV=HERE.parent/'pump_sample'
sys.path[:0]=[str(HERE),str(ORIGINAL)]
import projection as p
import collect as prior
import marks
from value import ENT,OUT
import value as m
from projection import ck,sha,encode,record,START,END
from events import T,D,canon,key
PIN='19b901149ec7ecbcfe3c766fbccca870a607882860785a1e92e885a43a883d19'
INPUT='174360d63e239133f83bda057cd7cefc765d3f1466e688cd3a35e8d8a6dcc862'
DESIGN='207e9380a5bf8ea2ad1096084509679a2fcbd940b827bc3d784b305786fe6ce1'
SHIFT=1792106100-START
def verified():
    ck(sha((ORIGINAL/'Design.json').read_bytes())==DESIGN==sha(marks.enc(prior.design())),'replay code')
    ck(sha((HERE/'Input.json').read_bytes())==INPUT==sha(encode(p.chunks(PIN))),'public projection')
    ck(ENT-SHIFT==1792023005 and OUT-SHIFT==1792023905 and END-START==2700)
def bars():
    # Prior verified schema, daily digest and full clock, separate open-interval lookups.
    marks.extract(False)
    _,blob=marks.files()
    with zipfile.ZipFile(io.BytesIO(blob))as z:
        rows=list(csv.reader(io.StringIO(z.read(z.namelist()[0]).decode()),strict=True))
    out=[]
    for boundary,offset in [(ENT-SHIFT,9),(OUT-SHIFT,24)]:
        r=rows[offset]
        ck(int(r[6])==(boundary-5)*1_000_000-1 and int(r[8])>0 and marks.D(r[5])>0)
        num=marks.D(r[4])*1_000_000
        ck(0<num==int(num))
        out.append(int(num))
    return out
def rows(k,report):
    prior_key=None
    make=D if k=='d'else T
    for tab in p.table.read(k):
        for batch in tab.to_batches(max_chunksize=4096):
            for t in map(make._make,zip(*(v.to_pylist()for v in batch.columns),strict=True)):
                q=key(t)if k=='d'else (t.ts,t.slot,t.idx,t.failed,t.seq)
                ck(prior_key is None or prior_key<q,'nonmonotonic')
                prior_key=q;report[k+'_projected']+=1
                yield t
def join(raw_trades,raw_details,total):
    dt=iter(raw_details)
    d=next(dt)
    prior_slot=None
    last_t=None;first=None
    previous_key=None
    for t in raw_trades:
        ck(t.venue in ('pumpswap','curve') and type(t.failed)is bool)
        if t.ts<START:
            total['o_earlier']+=1
            continue
        if t.ts>=END:
            total['o_later']+=1
            continue
        if first is None:
            first=t.ts
            ck(d.slot<t.slot and t.ts==START)
            while d.slot<t.slot:
                total['d_earlier']+=1;d=next(dt)
        if prior_slot is not None:
            ck(t.slot>=prior_slot and (t.slot!=prior_slot or t.ts==last_t),'slot chronology')
        prior_slot,last_t=t.slot,t.ts
        total['observed']+=1
        total[t.venue+('_failed'if t.failed else '_landed')]+=1
        if t.failed:
            ck(t.pool is None and t.migration_pool is None)
            total['failed']+=1
            yield t,None
        else:
            ck(d and d.venue==t.venue and key(t)==key(d),'one detail per landed event')
            ck(previous_key is None or previous_key<key(t),'transaction order')
            previous_key=key(t)
            total['landed']+=1
            yield t,d
            d=next(dt,None)
    ck(first==START and last_t==END-1 and d and d.slot>prior_slot,'bounded right edge')
    total['d_later']=1+sum(1 for z in dt)
    ck(total['o_earlier']>0 and total['o_later']>0)
    ck(total['o_projected']==total['o_earlier']+total['o_later']+total['observed'])
    ck(total['d_projected']==total['d_earlier']+total['d_later']+total['landed'])
    ck(total['observed']==total['landed']+total['failed'])
def graded(total,labels,groups):
    raw=join(rows('o',total),rows('d',total),total)
    for t,d in raw:
        reason=canon(t,d)
        groups[reason]+=1
        if reason=='kept':
            labels[prior.interpret(t,d)['tag']]+=1
            # Change the origin of the scenario clock only. Preserve all time differences.
            yield t._replace(ts=t.ts+SHIFT),d
def score():
    verified()
    prices=bars()
    c=Counter();labels=Counter();groups=Counter()
    history=graded(c,labels,groups)
    info,pools=prior.choose(history,labels)
    ck(info['all_labels']==dict(labels)and groups['kept']==sum(labels.values()))
    ck(sum(groups.values())==c['observed'])
    values=[]
    for ticket in m.PRINCIPAL:
        for cost in m.GAS:
            for setup in m.ACC:
                outcomes=[m.session(item,ticket,cost,setup,*prices)for item in pools]
                z=m.combine(outcomes)
                ck(sum(z['outcomes'].values())==info['choices'])
                if z['economic']['total']is not None:ck(z['economic']['total']-z['held']==z['spendable']['total'])
                values.append(dict(input=ticket,case=cost,accounts=setup,single=outcomes[0],coverage=z))
    ck(len(values)==18)
    return dict(prices=prices,events=dict(c),filters=dict(groups),summary=info,scenarios=values)
def design():
    verified()
    return dict(source=INPUT,prior=DESIGN,prior_plan=p.PLAN,price_source=marks.HASH,clock_origin_offset=SHIFT,
        method={f:sha((HERE/f).read_bytes())for f in ('projection.py','replay.py','test.py','Plan.md')})
def main(args):
    ck(__debug__ and sys.version_info[:2]==(3,12))
    if args==['design']:
        ck(not(HERE/'Replay.json').exists())
        print(record(HERE/'Design.json',encode(design())))
        return
    ck(len(args)==2 and args[0]in('score','verify'))
    plan=encode(design())
    ck(sha(plan)==args[1] and (HERE/'Design.json').read_bytes()==plan)
    result=score()
    data=encode(dict(seal=args[1],results=result))
    ck(plan==encode(design()))
    f=HERE/'Replay.json'
    if args[0]=='score':print(record(f,data))
    else:
        ck(f.read_bytes()==data)
        print('confirmed',sha(data))
    print(result['prices'],result['events'],result['filters'],result['summary'])
    for s in result['scenarios']:
        if s['case']=='standard' and s['accounts']=='target_bridge':
            print(s['input'],s['single'],s['coverage']['outcomes'],s['coverage']['spendable'])
if __name__=='__main__':main(sys.argv[1:])
