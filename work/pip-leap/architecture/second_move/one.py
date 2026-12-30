"""A single manual observation in one closed window. No background tasks."""
from origin import *
from dataclasses import asdict
import datetime
FILES=('Question.md','measure.py','origin.py','one.py','test_measure.py')
START_SHA='f5701d8bf1285357818acd0df9cacc887a65219e11e64a63ceb1539b05cbd3b1'
SEAL=ROOT/'Study.json'
def spec(book):
    need(sha(emit(book))==START_SHA)
    return dict(files={f:sha(get(ROOT/f))for f in FILES},reader=sha(get(SPOT)),
                entry=START_SHA,controls=m.matching(book['screen']['rows']),
                at={k:book[k]['opening']+DAY for k in KEYS})
def freeze():
    book=fixed()
    obj=spec(book)
    now=time.time();need(now<min(obj['at'].values())-600)
    print('frozen',save(SEAL,dict(terms=obj,locked=now)))
def verify(pin):
    data=get(SEAL);need(sha(data)==pin)
    h=parse(data)
    book=fixed();need(h['terms']==spec(book))
    need(h['locked']<min(h['terms']['at'].values())-600)
    return book
def allow(t,now,blocked,fresh):
    return m.numeric(t)and m.numeric(now)and t<=now<=t+178 and blocked is False and fresh is True
def query(group,pin):
    need(group in KEYS)
    book=verify(pin)
    ref=book[group];allowed={r['symbol']for r in ref['rows']}
    guard=ROOT/f'Begin-{group}.json';end=ROOT/f'Last-{group}.json'
    need(not guard.exists()and not end.exists())
    t=ref['opening']+DAY
    reader=imports()
    fetcher=reader.PublicSpot()
    now=time.time();block=False
    if group=='pilot':
        a=ROOT/'Begin-screen.json';b=ROOT/'Last-screen.json'
        if b.exists():
            before=parse(get(b))
            need(a.exists()and before['plan']==pin and before['group']=='screen')
            block=before.get('retry',0)>now
        elif a.exists():block=True
    need(t<=now<=t+178)
    rec=dict(plan=pin,group=group,request=now,status='cooldown' if block else 'unavailable',ticks={})
    save(guard,dict(group=group,at=now,plan=pin))
    if allow(t,time.time(),block,True):
        try:
            quotes=fetcher.read(now)
            done=time.time()
            rec['receipt']=done
            if not now<=done<=t+180:rec['status']='late'
            else:
                rec['status']='received'
                for v in quotes:
                    if v.symbol not in allowed:continue
                    tick=part(asdict(v))
                    if m.valid_exit(tick,t,done):
                        need(v.symbol not in rec['ticks'])
                        rec['ticks'][v.symbol]=tick
        except reader.PublicError as e:
            rec.update(receipt=time.time(),retry=e.retry_at)
    print(group,rec['status'],len(rec['ticks']),save(end,rec))
def restore(book,group,pin,b):
    need(group in KEYS)
    e=parse(b)
    if set(e)=={'status','plan','group'}and e['status']=='no reading':
        need(e['plan']==pin and e['group']==group)
        return {}
    need({'plan','group','request','status','ticks'}<=set(e)<={'plan','group','request','status','ticks','receipt','retry'})
    need(e['plan']==pin and e['group']==group)
    t=book[group]['opening']+DAY
    need(allow(t,e['request'],False,True))
    rows=e['ticks'];need(type(rows)is dict and set(rows)<={r['symbol']for r in book[group]['rows']})
    if e['status']=='received':
        need('retry'not in e and e['request']<=e['receipt']<=t+180)
        need(all(m.valid_exit(q,t,e['receipt']) for q in rows.values()))
    else:need(not rows and e['status']in ('unavailable','late','cooldown'))
    return rows
def settle(pin):
    book=verify(pin)
    need(time.time()>max(book[k]['opening']for k in KEYS)+DAY+180)
    reading={}
    for k in KEYS:
        p=ROOT/f'Last-{k}.json'
        if not p.exists():save(p,dict(plan=pin,status='no reading',group=k))
        result=parse(get(p))
        if 'request'in result:
            need(parse(get(ROOT/f'Begin-{k}.json'))==dict(group=k,at=result['request'],plan=pin))
        reading[k]=restore(book,k,pin,get(p))
    v=m.report(book,reading)
    print('final',save(ROOT/'Measured.json',v),'pairs',v['paired'],'closing rows',v['priced'])
    print(v['rates'][0]['delta'],v['holding']['fresh'])
if __name__=='__main__':
    cmd=sys.argv[1:]
    if cmd==['freeze']:freeze()
    elif len(cmd)==3 and cmd[0]=='query':query(cmd[1],cmd[2])
    elif len(cmd)==2 and cmd[0]=='finish':settle(cmd[1])
    else:raise SystemExit(2)
