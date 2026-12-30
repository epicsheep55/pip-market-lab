"""Synthetic layouts and reconciliation checks in this folder only."""
from verify import *
from copy import deepcopy
import unittest
for path in ['delay','wait_prices','small_quotes','separate']:
    sys.path.insert(0,str(HERE.parent/path))
import test_delay as td
import test_wait as tw
import test_periods as tf
import test_quotes as tq
import examine as pro

def papers():
    files={}
    for k,(d,s,_)in DIRS.items():
        base=HERE.parent/d
        files[k+'-plan.json']=read(base/(s+'.json'))
        files[k+'.md']=read(base/'Plan.md')
    return files
def timing(mode,n):
    packets={}
    for i in range(n*4):
        p=td.fixture(i)
        if mode=='blank'or mode=='mixed'and i in (1,16,25,42):
            p=dict(index=i,state='missing',cause='synthetic')
        elif mode=='mixed':
            if i%4==3 and i%3:p['rows']['BNB'][0].update(bid=97,ask=97.2)
            if i in (13,17,29,33):
                for m in td.GROUPS['related']:
                    if i!=29 or m!='JUP':td.mark(p['rows'][m][0],'MARKET_RISK','NO')
            if i==30:td.mark(p['rows']['JUP'][0],'OVEREXTENSION','NO')
        packets[i]=p
    data=td.study(packets,n)
    readings=[dict(index=k,state=r['state'],scheduled=td.scheduled(k),cause=r.get('cause'),started=r.get('started'),as_of=r.get('as_of'),received=r.get('received'))for k,r in packets.items()]
    doc=td.transport(dict(pin=DIRS['Timing'][2],through=n,files={str(k):None for k in packets},readings=readings,study=data))
    return dump(doc),packets

def quotes(mode,n,digest,packets):
    rows=[]
    for i in range(n):
        coin=prices.NAMES[i];u=prices.at(i)+2580;v=u+1200
        def leg(key,amount,value,at):
            q=tq.t.normalize(tq.quote(i,key,amount,value),i,key,amount)
            return dict(end=at,q=q)
        def event(items):
            return dict(state='closed',reason='priced',sent=[x['end']-.25 for x in items],legs=items)
        a=b=None
        if mode!='blank' and not(mode=='mixed'and i==3):
            start=leg('buy',620000,173363,u+6)
            qty=start['q']['floor']
            acts=[start]
            if not(mode=='mixed'and i in (0,7)):
                acts.append(leg('initial',qty,610000 if i%2 else 601375,u+12))
            a=event(acts)
            if mode=='mixed'and i==4:
                a['legs'][0]['q'].update(impact='3',eligible=False);a['legs']=a['legs'][:1]
                a['sent']=a['sent'][:1]
                a.update(state='missing',reason='impact above cap')
            elif not(mode=='mixed'and i==6):
                b=event([leg('later',qty,640000 if i%3 else 544422,v+3)])
        rows.append(pro.price_row(i,a,b,pro.match(i,packets)))
    return dump(dict(pin=DIRS['Quotes'][2],through=n,public=digest,files={},halted=False,rows=rows,summary=pro.totals(rows)))

def waits(mode,n,files):
    parts=[];sources={}
    for j in range(1,n+1):
        lo,hi=tw.window(j)
        a=[]
        if mode!='blank':
            for i in range(11):
                first=tw.sample(lo+3600+20*i,100,3+i,quote='possible' if i%3 else 'unsupported',group='weaker' if i==8 else 'aligned')
                later=tw.sample(lo+3900+20*i,101 if i%2 else 98,40+i,quote='possible' if i!=7 else 'cost')
                last=tw.sample(lo+4500+20*i,112 if i%4 else 75,60+i)
                a.append(tw.evidence(first,later if i!=9 else None,last if i!=1 else None))
        x=dict(pin=DIRS['Wait'][2],start=lo,end=hi,block=j,complete=mode!='blank'and(mode!='mixed' or j!=3),
            checks=0 if not a else 510,max_gap=50 if a else 9600,sizes={'500000':510 if a else 0},examples=a,counts={k:tw.describe([v for v in a if v['group']==k])for k in tw.GROUPS})
        buf=dump(x);files[f'Wait-{j}.json']=buf;sources[f'measure-{j}.json']=sha(buf);parts.append(x)
    return dump(dict(pin=DIRS['Wait'][2],sources=sources,study=tw.study(parts)))

def periods(mode,n,files):
    earlier=[];rows=[]
    for i in range(n):
        p=tf.fake(i,.97 if mode=='mixed'and i==2 else 1.01)
        if mode=='blank':p[0]=dict(i=i,state='missing')
        if mode=='mixed'and i==1:
            tf.group(p[3])['rows'].pop();tf.group(p[3])['count']=1
        if mode=='mixed'and i==3:p[2]=dict(state='missing')
        rows.append(tf.rec(p))
        doc=dict(pin=DIRS['Four'][2],through=i+1,records=rows,sources=[[]for x in rows],previous=earlier,summary=tf.make(rows))
        blob=dump(doc)
        files[f'Period-{i+1}.json']=blob
        earlier.append(sha(blob))

def fixture(mode,n=12,b=6,s=4):
    ok(mode in ('blank','mixed','complete'))
    files=papers()
    files['Timing.json'],packets=timing(mode,n)
    files['Quotes.json']=quotes(mode,n,sha(files['Timing.json']),packets)
    files['Wait.json']=waits(mode,b,files)
    periods(mode,s,files)
    return files
if __name__=='__main__':
    for mode in ['blank','mixed','complete']:
        m=check(fixture(mode))
        print(mode,[(k,len(dump(v))) for k,v in m.items()])
