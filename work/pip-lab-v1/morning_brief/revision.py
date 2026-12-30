"""Retrospective public counts. No balances or private files."""
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
import math,sys,time,collections,json,hashlib
from datetime import datetime,timezone
here=Path(__file__).resolve().parent
lab=here.parent
def ok(condition):
    if not condition: raise ValueError('counts unavailable')
def read(f):
    p=lab/f;ok(p==p.resolve() and p.is_relative_to(lab)and p.stat().st_size<2_000_000)
    return p.read_bytes()
def hx(b):return hashlib.sha256(b).hexdigest()
def store(name,d):
    p=here/name;ok(p.parent==here and p==p.resolve())
    b=(json.dumps(d,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    ok(p.read_bytes()==b)
    return hx(b)
def utc(t):return int(datetime.fromisoformat('2026-12-28T'+t+'+00:00').timestamp())
def seal():
    return {p:hx(read(p))for p in ('morning_brief/Plan.md','morning_brief/Reason.md','morning_brief/Design.json','morning_brief/revision.py','notice/check.py',
         'notice/Design.json','install_clock/installed.json','first_cost/Summary-5.json','screen_size/Review-5.json',
         'notice/Period-0.json','notice/Period-1.json','notice/Period-2.json')}
def report(h):
    method=seal()
    ok(hx(read('morning_brief/Revision.json'))==h and json.loads(read('morning_brief/Revision.json'))['method']==method)
    ok(method['notice/Design.json']=='5bbf858a3a8f17022a5860f3ef50144e8477e31f63d6d3a12cf082938f0f5d2a'and method['first_cost/Summary-5.json']=='d0cfc372922735bca97cc2bd256de1c9316a372b3aea2f665aba2629a69152cc'and method['screen_size/Review-5.json']=='bfe3a67f60e7f3c7ba12891da312399fcc27eb1c57ce6efe59b1e8dba2bd0d39')
    ok(method['notice/check.py']==json.loads(read("approval_groups/Design.json"))['inputs']['notice/check.py'])
    spec=spec_from_file_location('notice117',lab/'notice/check.py')
    n=module_from_spec(spec);spec.loader.exec_module(n)
    ok(n.method()==json.loads(read('notice/Design.json'))['inputs'])
    r=n.day.gate.visits();lot=n.parent.base.lot;parse=r.parse
    def detailed(v):
        t=lot.item(parse,v)
        if t['approved']:t['join']={k:v[k]for k in ('at','cycle','roster','votes','market_hash','evidence_hash')}
        return t
    r.parse=detailed
    start=utc('00:30:00');end=utc('12:18:00')
    raw,err=r.source(start,end)
    records,errors=lot.prepare(r,raw,err,start,end)
    allrows=[v for rows in records.values() for v in rows]
    # The public reader identifies nine reference-only rows. Recount bounded
    # originals independently and refuse any excluded approval or error.
    extra=0
    for suffix in ('.3','.2','.1',''):
        f=r.STATE/('decisions'+suffix+'.jsonl')
        if not f.exists():continue
        ok(f==f.resolve()and f.is_file() and f.stat().st_size<=9*1024*1024)
        for k in f.read_bytes().splitlines():
            v=r.decode(k)
            if not start<=v.get('at',0)<end:continue
            if v.get('reference_only')is not False or v.get('source')!='live'or v.get('event')in('error','breaker'):
                ok(v['at']>=utc('01:21:16')and v.get('reference_only') is True and v.get('source')=='live'and v.get('event') not in ('error','breaker','approval') and v.get('approved')is not True)
                extra+=1
    ok(extra==9 and dict(errors)=={'reference_or_other':extra})
    messages=n.notices(r)
    def summary(a,b):
        rows=[v for v in allrows if a<=v['at']<b]
        approved=[v for v in rows if v['approved']]
        pairs=set()
        def group(v):
            tag='repeat' if v['pool'] in pairs else 'first'
            pairs.add(v['pool'])
            return tag,v['join']
        ok(all(v['clean']and set(r.VETOES)<=v['yes']and r.MINIMUM<=v['yes']and len(v['yes'])>=10 for v in approved))
        result=n.classify_all([group(v)for v in approved],messages)
        amounts=collections.Counter(v['lot']['entry']if v['lot']else 0 for v in approved)
        vals=[(v['lot']['entry'],v['lot']['proceeds'])for v in approved if v['lot']]
        ok(sum(result['all'].values())==len(approved))
        return dict(start=a,end=b,reviews=len(rows),unique_pools=len({x['pool']for x in rows}),
             risk=sum(set(r.VETOES)<=x['yes'] for x in rows),mandatory=sum(r.MINIMUM<=x['yes']for x in rows),
             tens=sum(len(x['yes'])>=10 for x in rows),approvals=len(approved),approval_pools=len(pairs),
             approval_mints=len({x['pool'][0]for x in approved}),all_10=sum(len(v['yes'])==10 for v in approved),
             linked=result,approval_size_micro=dict(amounts),reverse_below=sum(a>b for a,b in vals),usable=len(vals),
             history=sum(x['clean'] for x in rows))
    for i in range(3):
        v=json.loads(read('notice/Period-%d.json'%i))
        ok(v['counts']==summary(v['from_utc'],v['until_utc'])['linked'])
    screen=summary(utc('02:00:00'),utc('12:00:00'))
    full=summary(utc('01:21:16'),end)
    ok(screen['reviews']==3594 and screen['approvals']==9)
    return dict(study=h,after_switch=full,screen=screen,matched_periods=3,excluded_reference_rows=extra)
def main(argv):
    ok(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
    if argv==['seal']:
        ok(not (here/'Revision.json').exists())
        print('sealed',store('Revision.json',dict(at=int(time.time()),method=seal())));return
    [proof]=argv
    x=report(proof)
    print('counts',store('Counts.json',x));print(x['after_switch']);print(x['screen'])
if __name__=='__main__':main(sys.argv[1:])
