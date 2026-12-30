"""Pinned parser with a manually driven, fully in-memory synthetic stream."""
import ast, hashlib, json, sys, types
from asyncio.exceptions import CancelledError
from collections import Counter
from email.utils import parsedate_to_datetime,formatdate
from pathlib import Path
from types import SimpleNamespace as NS
assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and __debug__
HERE=Path(__file__).resolve().parent
source=HERE.parents[1]/'entry_clock/boundary3/scratch/live/exchange.py'
allowed={HERE/'Method.md',HERE/'check.py',HERE/'Seal.json',HERE/'Evidence.json',source}
def guard(event,args):
    if event.startswith(('socket.','subprocess.','os.startfile','os.system')):raise AssertionError(event)
    if event=='open' and isinstance(args[0],str):
        p=Path(args[0]).absolute()
        if p.is_relative_to(HERE.parents[1]):
            assert p in allowed and p.resolve()==p,p
            if any(c in (args[1] or '') for c in 'wax+'):assert p==HERE/'Evidence.json'
sys.addaudithook(guard)
sha=lambda b:hashlib.sha256(b).hexdigest()
seal=json.loads((HERE/'Seal.json').read_bytes())
original=source.read_bytes()
assert sha(original)==seal['source']=='a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11'
assert sha((HERE/'Method.md').read_bytes())==seal['method']=='aef31f1bda742331dd8bfd0440e8a5aea947c1c3658deeddd73b80f36c1cce77'
assert sha(Path(__file__).read_bytes())==seal['script']
text=original.decode('utf-8')
tree=ast.parse(text)
parts=[f for f in tree.body if getattr(f,'name',None)in ('_unique','_get')]
assert [(n.name,n.lineno,n.end_lineno)for n in parts]==[('_unique',28,31),('_get',34,54)]
segments={n.name:sha(ast.get_source_segment(text,n).encode())for n in parts}
assert segments=={'_unique':'05908cf8ac801e03de70c4eb73674edc2c59053a8afc29186b8a0b5229da0d5c',
                  '_get':'9276736d130acfd2b1d88341684840293c700fef524a67507982168deb670647'}
limit=next(ast.literal_eval(n.value)for n in tree.body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='MAX_BODY')
assert limit==250000
fragment=ast.Module(body=parts,type_ignores=[])
assert not any(isinstance(n,(ast.Import,ast.ImportFrom)) for n in ast.walk(fragment))
assert not any(k in sys.modules for k in ['live','core','httpx','data'])
BASE=1800000000
BODY=b'{"fixture":1,"units":42}'
class Blocked(Exception):pass
class NoTransport(Exception):pass
def require(test,msg):
    if not test:raise Blocked(msg)
@types.coroutine
def point(label):
    yield label
class Timeout:
    def __init__(self,bound):assert bound==6
    async def __aenter__(self):return self
    async def __aexit__(self,*args):return False
class Stream:
    status_code=200
    def __init__(self,date,age,body):
        self.headers={}
        if date is not None:self.headers['date']=formatdate(BASE+date,usegmt=True)
        if age is not None:self.headers['age']=str(age)
        self.body=body
        self.calls=0;self.chunks=0;self.exits=0
    def stream(self,method,label,**kwargs):
        self.calls+=1
        assert self.calls==1 and method=='GET' and label=='fixture' and kwargs=={
            'params':{},'follow_redirects':False,'headers':{'Accept-Encoding':'identity','Cache-Control':'no-cache'},'timeout':5}
        return self
    async def __aenter__(self):
        await point('headers')
        return self
    async def __aexit__(self,*args):
        self.exits+=1
        await point('close')
        return False
    async def aiter_bytes(self,unit):
        assert unit==16384
        size=min((len(self.body)+1)//2,unit)
        for k in range(0,len(self.body),size):
            await point('first_chunk' if k==0 else 'next_chunk')
            self.chunks+=1
            yield self.body[k:k+size]
clock=NS(wall=0,readings=[])
def wall():
    clock.readings.append(clock.wall)
    return BASE+clock.wall/1000
env=dict(time=NS(time=wall),json=json,asyncio=NS(timeout=Timeout),httpx=NS(HTTPError=NoTransport),
         Blocked=Blocked,require=require,MAX_BODY=limit,parsedate_to_datetime=parsedate_to_datetime)
exec(compile(fragment,'copied_response_fragments','exec'),env)
counts=Counter()
def sample(date=0,age=0,end=400,body=BODY,at=None,exc=None,endwall=None,closing=None):
    client=Stream(date,age,body)
    event={'headers':250,'first_chunk':275,'next_chunk':end,'close':closing if closing is not None else end,
           'after_return':(closing if closing is not None else end)+1}
    assert 275<=end<=event['close']
    clock.readings=[]
    result={}
    async def caller():
        parsed=await env['_get'](client,'fixture',{},10)
        result['returned']=parsed
        await point('after_return')
        return parsed
    co=caller()
    label=None;sent=False;previous=0
    try:
        while True:
            if label==at and at and not sent:
                sent=True
                label=co.throw(exc())
            else:label=co.send(None)
            assert previous<=event[label]
            previous=event[label]
            clock.wall=endwall if endwall is not None and previous>=end else previous
    except StopIteration as done:
        assert done.value=={'fixture':1,'units':42} and type(done.value)is dict
        status='decoded'
    except CancelledError:
        status='cancel_propagated'
    except Blocked as error:
        status='blocked'
        result['reason']=str(error)
    finally:
        co.close()
    assert client.calls==1 and (at is None or sent)
    assert clock.readings in ([],[250])
    counts['synthetic_streams']+=1
    counts[status]+=1
    counts['parser_wall_reads']+=len(clock.readings)
    result.update(outcome=status,headers_at_ms=250,first_date_offset_s=date,age_header=age,
                  last_chunk_scheduled_ms=end,close_scheduled_ms=event['close'],wall_reads_ms=clock.readings,
                  delivered_chunks=client.chunks,cleanup_entries=client.exits,inject=at)
    if endwall is not None:result['end_wall_offset_ms']=endwall
    return result
def main():
    witnessed={}
    def check(name,expected='decoded',**kwargs):
        res=sample(**kwargs)
        assert res['outcome']==expected,(name,res)
        witnessed[name]=res
        return res
    good=check('fresh_twin',date=0,age=0)
    old=check('older_twin',date=-9,age=9)
    tied=check('exact_limit',date=-9,age=9,end=1000)
    late=check('one_ms_late',date=-9,age=9,end=1001)
    close=check('late_on_context_exit',date=-9,age=9,end=999,closing=1001)
    assert all(v['returned']==good['returned'] and v['wall_reads_ms']==[250]for v in [old,tied,late,close])
    assert late['last_chunk_scheduled_ms']+9000==10001
    pair=[]
    for row in [good,old]:
        date_ms=row['first_date_offset_s']*1000
        pair.append(dict(age_at_close_ms=400-date_ms,age_at_later_reference_ms=1200-date_ms))
    assert [q['age_at_close_ms']<=10000 for q in pair]==[True,True]
    assert [q['age_at_later_reference_ms']<=10000 for q in pair]==[True,False]
    assert 1200-750==450 and 450<=750 and 1200<=1500
    check('wall_rollback_during_body',date=-9,age=9,end=1100,endwall=200)
    check('clock_stalled_during_body',date=-9,age=9,end=1100,endwall=250)
    check('absent_age',age=None)
    check('future_within_tolerance',date=5)
    check('future_above_tolerance','blocked',date=6)
    check('stale_at_headers','blocked',date=-10)
    check('age_out_of_range','blocked',age=11)
    check('age_not_numeric','blocked',age='old')
    check('missing_date','blocked',date=None)
    check('duplicate_json_key','blocked',body=b'{"fixture":1,"fixture":2}')
    check('oversize_chunks','blocked',body=b'X'*(limit+1))
    check('injected_timeout','blocked',at='next_chunk',exc=TimeoutError)
    for stage in ('headers','first_chunk','next_chunk','close','after_return'):
        result=check('cancel_'+stage,'cancel_propagated',at=stage,exc=CancelledError)
        assert ('returned'in result)==(stage=='after_return')
        assert result['cleanup_entries']==int(stage!='headers')
    grid=Counter()
    for dt in (0,-8,-9):
        for age in (0,9,10):
            for end in (300,400,750,999,1000,1001,1100,1250,1499):
                r=sample(date=dt,age=age,end=end)
                assert r['returned']==good['returned'] and r['wall_reads_ms']==[250]
                grid['decoded_streams']+=1
                expired=end-dt*1000>10000
                grid['date_expired_at_close']+=expired
                grid['sensitivity_elapsed_age_expired_at_close']+=age*1000+(end-250)>10000
                for delta in (0,1,250,450,750):
                    finish=end+delta
                    if finish>1500:continue
                    grid['timelines']+=1
                    grid['positive_delay_timelines']+=delta>0
                    grid['date_expired_at_later_check']+=finish-dt*1000>10000
                    grid['date_fresh_at_close_but_late_at_later_check']+=not expired and finish-dt*1000>10000
                    grid['both_bounds_fresh_at_close_but_date_late_at_later_check']+=(
                        not expired and age*1000+(end-250)<=10000 and finish-dt*1000>10000)
    assert grid['decoded_streams']==81 and grid['both_bounds_fresh_at_close_but_date_late_at_later_check']>0
    assert len(witnessed)==22 and counts['synthetic_streams']==103
    evidence=dict(scope='Offline synthetic response parser only. No app imports, route, real request, or runtime data.',
                  seal_sha256=sha((HERE/'Seal.json').read_bytes()),extracted_function_sha256=segments,
                  body_sha256=sha(BODY),named_cases=witnessed,grid=dict(grid),totals=dict(counts),
                  later_reference=dict(close_ms=400,delay_start_ms=750,finish_ms=1200,twin_date_ages=pair),
                  limitations='Passive timeout. Cancellations thrown into the manual coroutine driver. Elapsed Age is a separate sensitivity. Grid timings share streams.')
    data=(json.dumps(evidence,sort_keys=True,indent=2)+'\n').encode()
    p=HERE/'Evidence.json'
    if p.exists():assert p.read_bytes()==data
    else:
        with p.open('xb')as f:f.write(data)
    print(dict(counts),dict(grid),sha(data))
if __name__=='__main__':main()
