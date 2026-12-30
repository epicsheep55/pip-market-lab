"""Read-only clarification of the existing price and Sniper decisions."""
import sys
import json
import native as n
import morning as am
import service_notes as prior
from native import ok

QUOTES={
    'Buy quote outside the 3% limit for the market quote.':'buy',
    'Buy blocked. Exit quote outside the 3% limit for the market quote.':'resale',
    'Entry price moved after voting':'earlier',
    'Route differs too far from the market quote':'route'
}
PRICE={'buy':'Buy quote outside 3% market range',
       'resale':'Resale quote outside 3% market range',
       'earlier':'Market price moved after voting',
       'route':'Route outside market price range'}
TRIGGER={'Below recent average':'average','Outside momentum range':'momentum',
         'Outside support range':'support'}
FILES=['price_reason.py','test_price_reason.py','PriceChecks.md','service_notes.py','morning.py']


def quotes(raw,start,stop):
    output=[]
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b'\n'):
            continue
        event=json.loads(line)
        value=event.get('message')
        if type(value) is str and value in QUOTES and start<=event['at']<stop:
            output.append([event['at'],QUOTES[value]])
    return output


def chart(row):
    from capture import evidence
    from agents.market import entry_signal
    ballot,=[v for v in row['votes'] if v['agent']=='SNIPER_EXEC']
    if ballot['vote']!='NO' or not ballot['reason'].startswith('Entry trigger failed · '):
        return None
    candidate=evidence(row)
    status,detail=entry_signal(candidate)
    ok(status in TRIGGER and ballot['reason']=='Entry trigger failed · '+detail,'entry signal mismatch')
    bars=candidate.closes[-6:]
    return dict(test=TRIGGER[status],count=len(bars),price=candidate.price,mean=sum(bars)/len(bars))


def name(j):
    ok(9<=j<=am.MAX_PART,'incorrect segment')
    return f'price-explanation-{j:02d}.json'


def capture():
    from capture import STATE,journal
    records,known,stop,_,j=am.parts()
    start=am.START if j==9 else n.read(am.name(j))['lo']
    path=STATE/'execution.jsonl'
    ok(path.is_file() and path.resolve()==path and 0<path.stat().st_size<9_000_000,'invalid notices')
    marks=quotes(path.read_bytes(),start,stop)
    ok([s for s,k in marks]==[s for s,k in known if start<=s<stop and k=='market'],'price evidence')
    keys={(x['cycle'],x['digest']):x for x in records if start<=x['t']<stop and x['stage']=='market'
          and x['yes']>=10 and 'Sniper' in x['required']}
    tests=[]
    if keys:
        for raw in journal(STATE,start):
            link=(raw['cycle'],raw['evidence_hash'])
            if start<=raw['at']<stop and link in keys:
                expected=keys.pop(link)
                ok(am.compact(raw)==expected,'unexpected vote')
                result=chart(raw)
                if result:
                    tests.append([*link,result])
        ok(not keys,'missing market record')
    doc=dict(start=start,end=stop,chart=tests,marks=marks,files=n.hashes(FILES+[am.name(j)]))
    print(n.write(name(j),doc),len(tests),'entry details',len(marks),'price details')


def apply(case,v,pts,marks,signals):
    if case['passed'] and case['status']==am.NOTICE['market']:
        found=[(s,k) for s,k in marks if 0<=s-v['t']<=30]
        if len(found)==1 and sum(0<=found[0][0]-p<=30 for p in pts)==1:
            t,kind=found[0]
            case.update(status=PRICE[kind],price_note=kind,delay=t-v['t'])
    key=v['cycle'],v['digest']
    if key in signals:
        x=signals.pop(key)
        ok(not case['passed'] and 'Sniper' in case['missing'] and 3<=x['count']<=6
           and 0<x['price']<1e20 and 0<x['mean']<1e20,'invalid chart')
        if x['test']=='average':
            ok(x['price']<x['mean'],'average mismatch')
            label=f"${x['price']:.8g} below {x['count']}-bar average of ${x['mean']:.8g}"
        else:
            label={'momentum':'Momentum outside range','support':'Price outside support range'}[x['test']]
        case['chart_note']=x['test']
        if case['missing']==['Sniper']:
            case['status']=label
        else:
            case['status']+=' · Sniper · '+label


def updated():
    state=prior.updated()
    votes,events,_,_,last=am.parts()
    if last<9:
        return state
    marks=[]
    signals={}
    for j in range(9,last+1):
        doc=n.read(name(j))
        segment=n.read(am.name(j))
        lo=am.START if j==9 else segment['lo']
        ok(doc['files']==n.hashes(FILES+[am.name(j)]) and doc['start']==lo and doc['end']==segment['hi']
           and all(lo<=t<doc['end'] and kind in PRICE for t,kind in doc['marks']),'segment mismatch')
        marks.extend(doc['marks'])
        for cycle,digest,data in doc['chart']:
            ok((cycle,digest) not in signals,'duplicate entry')
            signals[cycle,digest]=data
    ok([t for t,k in marks]==[t for t,k in events if k=='market'],'market notice mismatch')
    selected=[v for v in votes if v['stage']=='market' and v['yes']>=10]
    pts=[v['t'] for v in selected if v['approved']]
    for case,v in zip(state['cases'],selected,strict=True):
        ok(case['time']==am.local(v['t']) and case['passed']==v['approved'] and case['token']==v['symbol'],'case mismatch')
        apply(case,v,pts,marks,signals)
    ok(not signals,'extra chart observation')
    return state


if __name__=='__main__' and sys.argv[1]=='capture':
    capture()
