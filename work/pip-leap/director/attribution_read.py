"""Read exact approved Entry Cost summaries only. No source discovery or retrieval."""
from attribution_core import *
from hashlib import sha256
import re,json

PLAN='da343317d740bbe6fdcbabbaf855d4e1ea38c17a07cceff7c358220fd8095afe'
SCHEMA='489a5210be670420cfd03d10090fa68f4b7655bfe23b5f5b5a40a42600e074f6'

def unique(items):
    d={}
    for k,v in items:
        require(k not in d,'duplicate field')
        d[k]=v
    return d

def reject(*_):
    raise ValueError('unexpected non-finite or approximate amount')

def exact(x):
    require(type(x)is str and len(x)<=500 and
            re.fullmatch(r'-?(?:0|[1-9][0-9]*)(?:/[1-9][0-9]*)?',x),'fraction expected')
    return F(x)

def optional(x):
    return None if x is None else exact(x)

def head(t):
    return dict(opening=optional(t['begin']),ending=optional(t['end']),
                start_time=t['first_time'],end_time=t['second_time'],
                start_slot=t['first_slot'],end_slot=t['second_slot'])

def terms(rec,t):
    require(type(rec.get('state'))is str and rec['state'],'missing status')
    case=rec['case']
    D=BASIS[case]
    size=rec.get('size')
    opening=t['opening']
    closing=t['ending']
    want=None
    if opening is not None and opening>0:
        upper=amount(opening,D)
        want=upper if upper>=MIN else None
        require(size==want,'reported size does not match mark and deposit')
    leg=rec.get('leg')or {}
    require(type(leg)is dict,'sale evidence type')
    if rec['state']!='complete':
        # A disclosed unavailable result remains unavailable. A supported
        # purchase can precede an unpriced timed sale. Never use original.
        require(rec.get('outcome')is None,'incomplete row with stated outcome')
        quantity=leg.get('quantity')
        if leg.get('stage')=='priced' and all(x is not None and x>0 for x in (opening,closing)):
            require(not whole(t['start_slot']) or not whole(t['end_slot']) or
                    not whole(t['start_time'])or not whole(t['end_time'])or
                    not 900<=t['end_time']-t['start_time']<=1140 or
                    t['end_slot']<=t['start_slot'],'priced evidence withheld')
        return Terms(size,quantity,None,None)
    require(want is not None and whole(size) and closing is not None and closing>0,'unverified completion')
    require(leg.get('stage')=='priced' and whole(leg.get('quantity')) and whole(leg.get('sale')),'no sale')
    y=leg['sale']
    out=rec['outcome']
    require(type(out)is dict and whole(out['sale']) and out['sale']==y and
            type(out['before_charges'])is int and out['before_charges']==y-size,'gross sale mismatch')
    net=exact(out['after_deposit'])
    require(net==y-size-((D+FEE)*opening+FEE*closing)/1000,'entry amount mismatch')
    return Terms(size,leg['quantity'],y,net)

def load_release(raw,digest,through):
    require(type(raw)is bytes and sha256(raw).hexdigest()==digest and digest!=SCHEMA,'unverified or sample release')
    require(type(through)is int and 3<=through<=9,'release cutoff')
    data=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique,parse_constant=reject,parse_float=reject)
    require(type(data)is dict and type(data['through'])is int and data['through']==through,'release index')
    for k,x in {'fee':FEE,'original':ORIGINAL,'limit':LIMIT,'minimum':MIN}.items():
        require(type(data[k])is int and data[k]==x,'constant')
    require(data['case']==BASIS and all(type(v)is int for v in data['case'].values()),'account assumptions')
    meta={}
    rows={}
    source={}
    for opened in data['openings']:
        i=opened['index']
        require(type(i)is int and 2<=i<=through,'unexpected window')
        if i==2:continue
        require(i not in meta,'duplicate opening')
        meta[i]=head(opened)
        rows[i]={}
        source[i]=dict(opening=opened,rows={})
    require(set(meta)==set(range(3,through+1)),'incomplete openings')
    bysize={}
    for record in data['rows']:
        i=record['index']
        require(type(i)is int and 2<=i<=through,'unexpected price row')
        if i==2:continue
        key=record['asset'],record['style'],record['case']
        require(key in TERMS and key not in rows[i],'unknown or repeated entry')
        leg=terms(record,meta[i])
        if leg.size is not None:
            comparable=(i,key[:2],leg.size)
            marks=(leg.acquired,leg.sale)
            require(bysize.setdefault(comparable,marks)==marks,'same path, same size, conflicting marks')
        rows[i][key]=leg
        source[i]['rows']['/'.join(key)]=record
    digests={str(i):sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
             for i,value in source.items()}
    windows=[Window(index=i,rows=rows[i],**meta[i])for i in range(3,through+1)]
    return windows,digests

def verify(raw,digest,through,previous=None):
    windows,links=load_release(raw,digest,through)
    if previous is not None:
        require(set(previous)==set(map(str,range(3,through)))and
                all(links[k]==v for k,v in previous.items()),'changed earlier release')
    report=evaluate(windows)
    report.update(source=digest,protocol=PLAN,links=links,
        scope='Independent replay from the released Entry cost summary only. No chain or fill verification.')
    return report
