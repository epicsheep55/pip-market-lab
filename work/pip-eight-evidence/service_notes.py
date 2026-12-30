"""Supplement saved observations with fixed local market refusal categories."""
import ast,json,sys
import native as n
from native import ok
import morning as m
import pool_notices as pool
import approval_timing as timing
import check_notices as initial

LABELS={
    'service':'Market provider refused a request',
    'data':'Market data unavailable or invalid',
    'old':'Market data expired',
    'route':'Entry or resale route could not be verified',
    'limits':'Amount or account limit prevented entry',
    'approval':'Fresh vote or evidence required',
    'unsigned':'Unsigned purchase check failed'
}
EXACT={
    'Market provider refused this request':'service',
    'Market provider unavailable or response malformed':'data',
    'Stale market response':'old',
    'Quote expired':'old',
    'Market response unavailable':'data',
    'Oversized market response':'data',
    'Missing or stale entry evidence':'old',
    'Order evidence expired during recheck':'old',
    'Wallet refresh required':'old',
    'Order eligibility changed':'approval',
    'Entry price moved after voting':'approval',
    'Missing or expired token account cost':'old',
    'Entry and fees exceed size limits':'limits',
    'Network cost or SOL reserve check failed':'limits',
    'USD notional below minimum':'limits',
    'No room for the minimum ticket and network costs':'limits',
    'Account cost exceeded the verified estimate':'limits',
    'Return route requires unbudgeted wrapped SOL account rent':'limits',
    'Smaller ticket would return less than 95% after estimated fees':'limits',
}
FILES=['service_notes.py','test_service_notes.py','ProviderNotices.md','pool_notices.py','check_notices.py','morning.py']


def catalog():
    # Only exact, compile-time refusal strings. Never export message contents.
    corpus=n.ROOT.parent/'pip-market-coverage'/'live'
    table=EXACT.copy()
    for name,kind in [('exchange.py','unsigned'),('admission.py','approval')]:
        source=ast.parse((corpus/name).read_text('utf-8-sig'))
        for node in ast.walk(source):
            if isinstance(node,ast.Call)and isinstance(node.func,ast.Name) and node.func.id in ('require','Blocked') and node.args:
                last=node.args[-1]
                if isinstance(last,ast.Constant)and type(last.value)is str:
                    table.setdefault(last.value,kind)
            if isinstance(node,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='_BUILD_REASONS'for t in node.targets):
                labels=set(ast.literal_eval(node.value).values())|{'Unsupported or inconsistent route.','Invalid price impact estimate.'}
                for label in labels:
                    for prefix in ('Buy route blocked. ','Buy blocked. Exit quote failed. '):
                        table[prefix+label]='route'
    return {k:v for k,v in table.items() if k not in timing.CODES and k not in pool.STATUS and not initial.status_type(k)}


def select(raw,start,stop):
    out=[]
    labels=catalog()
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b'\n'):continue
        d=json.loads(line)
        msg=d.get('message')
        if type(msg)is str and msg in labels and start<=d['at']<stop:out.append([d['at'],labels[msg]])
    return out


def name(j):
    ok(8<=j<=m.MAX_PART,'notice sequence')
    return f'service-note-{j:02d}.json'


def saved(j):
    events=[]
    for i in range(8,j+1):
        d=n.read(name(i))
        base=n.read(m.name(i))
        lo=m.START if i==8 else base['lo']
        ok(d['files']==n.hashes([*FILES,m.name(i)]) and d['start']==lo and d['end']==base['hi']
           and all(lo<=t<base['hi'] and k in LABELS for t,k in d['events']),'event mismatch')
        events+=d['events']
    return events


def capture():
    from capture import STATE
    _,_,end,_,j=m.parts()
    lo=m.START if j==8 else n.read(m.name(j))['lo']
    p=STATE/'execution.jsonl'
    ok(p.resolve()==p and p.is_file() and 0<p.stat().st_size<9_000_000,'missing events')
    raw=p.read_bytes()
    events=select(raw,lo,end)
    ok(saved(j-1)+events==select(raw,m.START,end),'event coverage')
    print(n.write(name(j),dict(events=events,start=lo,end=end,files=n.hashes([*FILES,m.name(j)]))),len(events))


def associate(case,t,points,known,extra):
    found=[(s,k)for s,k in extra if t<=s<=t+30]
    if not found:return
    if (len(found)!=1 or any(t<=s<=t+30 and k in m.NOTICE for s,k in known)
        or sum(0<=found[0][0]-v<=30 for v in points)!=1):
        case['status']='Multiple possible matches'
        case.pop('delay',None)
        case.pop('pool_note',None)
        return
    at,code=found[0]
    if code in LABELS:
        ok(case['status'] in ('No matching notice','Awaiting notice'),'unclear')
        case.update(status=LABELS[code],service_note=code,delay=at-t)


def updated():
    x=pool.updated()
    rows,known,_,_,j=m.parts()
    more=pool.read_all(j)+saved(j)
    top=[v for v in rows if v['stage']=='market' and v['yes']>=10]
    points=[v['t']for v in top if v['approved']]
    for case,v in zip(x['cases'],top,strict=True):
        if case['passed']:associate(case,v['t'],points,known,more)
    return x


def aggregates(j,base):
    if j<3:return base
    _,_,end,_,part=m.parts()
    pts,x,_=initial.data(j)
    known=x['events']+n.read(f'more-status-{j}.json')['events']
    more=[[t,'skipped'] for t,k in pool.read_all(part)+saved(part) if t<=x['through']]
    if not more:return base
    result=initial.link(pts,known,more,x['through'])
    ok(x['through']<=end and sum(result.values())==sum(base.values()),'notice mismatch')
    return result


if __name__=='__main__':
    if 'capture' in sys.argv:capture()
    print([v for v in updated()['cases'] if 'service_note'in v][-3:])
