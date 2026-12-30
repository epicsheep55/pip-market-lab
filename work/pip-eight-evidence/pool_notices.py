"""Supplement a saved study with a narrow set of previously unrecognized wallet notices."""
import json,sys
import native as n
import morning as m
from native import ok

LABELS={
    'pool_or_age':'Different pool or older price',
    'pool':'Pool did not match the vote',
    'older':'Price older than the vote evidence',
    'forward':'Buy route used another pool',
    'reverse':'Resale route used another pool',
    'reference':'Independent price or depth unavailable'
}
STATUS={
    'Entry quote changed pools or predates the ballot evidence':'pool_or_age',
    'Entry quote did not match the approved pool.':'pool',
    'Entry quote was older than the price used for the vote.':'older',
    'Entry route uses an unaudited pool':'forward',
    'Return quote uses an unaudited pool':'reverse',
    'Missing independent price or depth':'reference'
}
FILES=['pool_notices.py','PoolNotices.md','test_pool_notices.py','morning.py','check_notices.py']


def extract(raw,start,stop):
    result=[]
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b'\n'):continue
        item=json.loads(line)
        t=item['at']
        msg=item.get('message')
        if type(msg)is str and msg in STATUS and start<=t<stop:result.append([t,STATUS[msg]])
    return result


def link(t,points,known,more):
    candidates=[(a,label)for a,label in more if t<=a<=t+30]
    if not candidates:return None
    if len(candidates)>1 or any(t<=s<=t+30 and k in m.NOTICE for s,k in known):return 'unclear'
    a,label=candidates[0]
    ok(label in LABELS,'unknown category')
    return label if sum(0<=a-p<=30 for p in points)==1 else 'unclear'


def file(j):
    ok(7<=j<=m.MAX_PART,'part')
    return f'pool-note-{j:02d}.json'


def read_all(j):
    events=[]
    for i in range(7,j+1):
        doc=n.read(file(i))
        base=n.read(m.name(i))
        begin=m.START if i==7 else base['lo']
        ok(doc['files']==n.hashes([*FILES,m.name(i)]) and doc['lo']==begin and doc['hi']==base['hi'] and
           all(begin<=t<base['hi'] and k in LABELS for t,k in doc['events']),'pool record mismatch')
        events+=doc['events']
    return events


def capture():
    from capture import STATE
    _,_,end,_,j=m.parts()
    begin=m.START if j==7 else n.read(m.name(j))['lo']
    path=STATE/'execution.jsonl'
    ok(path.exists() and path.resolve()==path and 0<path.stat().st_size<9_000_000,'execution history')
    raw=path.read_bytes()
    combined=extract(raw,m.START,end)
    old=read_all(j-1)
    extension=extract(raw,begin,end)
    ok(combined==old+extension,'notice coverage changed')
    item=dict(events=extension,lo=begin,hi=end,files=n.hashes([*FILES,m.name(j)]))
    print(n.write(file(j),item),len(extension),'pool notices')


def updated():
    x=m.report()
    rows,known,end,_,j=m.parts()
    extra=read_all(j)
    top=[r for r in rows if r.get('stage')=='market' and r['yes']>=10]
    points=[v['t']for v in top if v['approved']]
    for v,src in zip(x['cases'],top,strict=True):
        if not v['passed']:continue
        tag=link(src['t'],points,known,extra)
        if tag is None:continue
        if tag=='unclear':
            v['status']='Multiple possible matches'
            continue
        ok(v['status']in ('No matching notice','Awaiting notice'),'overlap')
        stamp,=[s for s,k in extra if k==tag and src['t']<=s<=src['t']+30]
        v.update(status=LABELS[tag],pool_note=tag,delay=stamp-src['t'])
    return x


def aggregates(j,original):
    if j<3:return original
    import check_notices as c
    _,_,end,_,part=m.parts()
    pts,x,_=c.data(j)
    known=x['events']+n.read(f'more-status-{j}.json')['events']
    more=[[a,k]for a,k in read_all(part)if a<=x['through']]
    if not more:return original
    matched=c.link(pts,known,[[a,'skipped']for a,k in more],x['through'])
    ok(x['through']<=end and sum(matched.values())==sum(original.values()),'notice boundary')
    return matched


if __name__=='__main__':
    if 'capture' in sys.argv:capture()
    print([r for r in updated()['cases'] if 'pool_note' in r][-3:])
