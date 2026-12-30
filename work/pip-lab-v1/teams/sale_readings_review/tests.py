"""PIP-92 synthetic fixtures only. No period, session, application or service imports."""
import ast,hashlib,json,sys,runpy,re
from pathlib import Path
from decimal import Decimal as D
from types import SimpleNamespace as NS
from collections import Counter
from itertools import product
from copy import deepcopy
HERE=Path(__file__).resolve().parent
def local(file):return NS(**runpy.run_path(str(HERE/file)))
c=local('challenge.py')
a=local('verify.py')
PIN='c'*64
def wire(x):return (json.dumps(x,allow_nan=False,sort_keys=True)+'\n').encode()
def h(b):return hashlib.sha256(b).hexdigest()
def rejecting(func,*args):
    try:func(*args)
    except ValueError:return
    raise AssertionError('negative case was accepted')
def operator():
    day=dict(re=re)
    c.select(day,c.LAB/'day/collect.py','check fixed_only')
    lib=dict(check=day['check'])
    c.select(lib,c.LAB/'quote_lots/record.py','merge')
    lot=dict(D=D)
    c.select(lot,c.LAB/'quote_lots/quantities.py','compare choices')
    opp=dict(Counter=Counter,re=re,day=NS(**day),lib=NS(**lib),lot=NS(**lot),check=day['check'],
             gap=NS(D=D,DELAYS={'quarter':(900,1800),'late':(2700,3300)}))
    c.select(opp,c.OP,'LIMITED FIELDS PRIMARY BACKUP PREFIX END DETAIL field detail note checked_note count margins validate assemble')
    return NS(**opp)
def notes(op):
    got=c.readings(vars(op))
    good={'one_current':('sparse','not_reported'),'five_current':('sample','not_reported'),
          'full_page_plus_one':('sample','not_reported'),'local_then_sparse':('local_limit','sparse'),
          'cooldown_then_full':('cooldown','sample'),'server_failure_then_none':('unavailable','no_fresh'),
          'primary_cooldown':('cooldown','not_reported'),'primary_429':('429','not_reported'),
          'missing_issuer_transport':('unavailable','not_reported'),'no_fresh':('no_fresh','not_reported')}
    absent=('unknown','not_reported')
    assert all(v==good.get(k,absent) for k,v in got.items())
    n=0
    allowed={'HTTP 429':'429','HTTP 429 cooldown':'cooldown','local request limit':'local_limit',
             'HTTP 503':'unavailable','unavailable':'unavailable'}
    for prefix,extra,venue,denom in product([*allowed,'HTTP 403','timeout','no fresh swaps','HTTP 200'],
        ['no fresh swaps','stale or invalid pool quote','5 swaps in 5m sample, 2 signers, 3 repeat swaps, 1 tracked signers'],
        ['pumpswap','raydium','unknown'],['direct','wrapped','other']):
        raw=['GeckoTerminal: '+prefix+' / Shrine: '+extra+' (WSOL converted at observed SOL/USD)']
        expected=absent
        if prefix in allowed and venue=='pumpswap' and denom=='wrapped':
            detail='no_fresh' if extra.startswith('no ') else 'unknown' if extra.startswith('stale') else 'sample'
            expected=allowed[prefix],detail
        assert op.checked_note(raw,venue,denom)==expected
        n+=1
    return dict(note_examples=len(got),eligibility_combinations=n)
def chronology(op):
    # First approved start is just inside hour one, the other is exactly at
    # hour two. A later complete price cannot replace a skipped first review.
    start=10000
    def make(t,cycle,pool='X',state='skipped_sale',approved=False,quoted=False):
        return dict(at=float(t),cycle=cycle,pool=(pool,'pool','quote','pumpswap','program'),
                    denomination='wrapped',approved=approved,clean=True,quote_state=state,
                    diagnosis=('no_count','429','sparse'),
                    lot=dict(buy=D(str(t)),sale=D(str(t)),units=10,scale=4) if quoted else None)
    anchor=D(start)+D('3599.25')
    x=[make(anchor,1,state='verified_full',approved=True,quoted=True)]
    for i,t in enumerate(('899.999','900','1200','1800','1800.001','2699.999','2700','3300','3300.001'),2):
        x.append(make(anchor+D(t),i,state='verified_full' if i==4 else 'skipped_sale',quoted=i==4))
    y=[make(start+3600,11,'Y','verified_full',True,True),make(start+4500,12,'Y')]
    qr={'approved':{k:dict(visits={'later_quote':n},missing={'skipped_sale':1}) for k,n in [('quarter',3),('late',2)]}}
    g=op.assemble(None,{'X':x,'Y':y},start,qr)
    a.groups(g)
    assert [(g[k]['n'],g[k]['skipped']) for k in ('all','quarter_first','quarter_all','late_first','late_all')]==[(12,9),(1,1),(3,2),(1,1),(2,2)]
    # Inspect an adverse tie, reversed cycle and changed first state without
    # filtering away the underlying repeated visit denominator.
    for mode in ('tie','cycle','earlier_failure','anchor'):
        rows=deepcopy(x)
        sq=deepcopy(qr)
        sq['approved']['quarter']['missing']={}
        if mode=='tie':
            rows[3]['at']=rows[2]['at']
        if mode=='cycle':rows[2]['cycle']=1
        if mode=='earlier_failure':rows[2]['clean']=False
        if mode=='anchor':
            rows[0]['clean']=False
            sq['approved']['late']['missing']={}
        t=op.assemble(None,{'X':rows},start,sq)
        a.groups(t)
        assert (t['quarter_first']['n'],t['quarter_all']['n'])==(0,3)
    return dict(exact_endpoints=4,adjacent_outside=4,adverse_variants=4,
                first_skips_kept_after_better_later_quote=True,second_hour_start_excluded=True)
def summary(rows):
    # Distinct construction by iterative counting, in lieu of aggregate code.
    g=dict(n=0,skipped=0,limited=0,backup_seen=0,limited_backup=0,limited_no_sellers=0,fields={},primary={},backup={})
    for row in rows:
        g['n']+=1
        if row is None:continue
        f,p,b=row
        g['skipped']+=1
        seen=b!='not_reported'
        if seen:g['backup_seen']+=1
        if p in ('429','cooldown','local_limit'):
            g['limited']+=1
            if seen:g['limited_backup']+=1
            if f in ('no_count','zero'):g['limited_no_sellers']+=1
        for name,x in zip(('fields','primary','backup'),row):
            g[name][x]=g[name].get(x,0)+1
    return g

def sample(i):
    q=[('no_count','429','sparse'),None]
    l=[None,('stale','unavailable','sample')]
    w=[None,*q,*l]
    d=[('looks_current','unknown','not_reported')]*(1+i%3)
    o=[('identity','local_limit','not_reported')]
    groups={key:summary(rows) for key,rows in
            [('all',w+d+o),('direct',d),('wrapped',w),('other',o),('quarter_first',q[:1]),
             ('quarter_all',q),('late_first',l[:1]),('late_all',l)]}
    t=a.START+i*7200
    n=groups['all']['n']
    scan=dict(first_hour=n-2,first_approved=1,rows=n,pools=3,
              grades={'no_full_quote':n-2,'usable':2})
    stats=dict(anchors=1,checks={k:dict(attempts=1,counts={'later_quote':1}) for k in ('quarter','late')})
    pair=dict(pin=a.PAIR_PIN,index=i,start=t,end=t+7200,outcome=dict(scan=scan,groups=dict(approved=stats)))
    approved={}
    for k,tag in (('quarter','skipped_sale'),('late','skipped_chart')):
        approved[k]=dict(n=1,original={'later_quote':1},missing={tag:1},
                         visits={'later_quote':2} if k=='late' else {'later_quote':1,'exact':1})
    gap=dict(pin=a.GAP_PIN,index=i,source=h(wire(pair)),groups=dict(approved=approved))
    sale=dict(index=i,pin=PIN,pair=h(wire(pair)),gap=h(wire(gap)),groups=groups)
    return sale,pair,gap
def bundle(objects):
    raw=tuple(map(wire,objects))
    return tuple(map(h,raw)),raw
def join(items):
    if not items:return None
    if type(items[0])==int:return sum(items)
    return {k:join([t[k]for t in items if k in t])for k in set().union(*map(set,items))}
def aggregate(n,missing):
    data=[None if i in missing else sample(i)for i in range(n)]
    rows=[bundle(x) if x else None for x in data]
    total=dict(n=n,missing=list(missing),pin=PIN,inputs=[x[0][0] if x else 'missing' for x in rows],
               early=join([x[0]['groups']for x in data[:2] if x]),fresh=join([x[0]['groups']for x in data[2:] if x]))
    return rows,total
def subset_example():
    full=[('no_count','429','sparse'),('stale','unknown','not_reported')]
    g={key:summary([])for key in a.KEYS}
    for k in ('all','wrapped','quarter_all'):g[k]=summary(full)
    g['quarter_first']=summary([('stale','429','not_reported')])
    return g
def arithmetic(op):
    # Check the independent and operator validators on the same synthetic
    # group, then test approval chaining, drift and adverse marginal counts.
    for i in range(10):
        sale,pair,gap=sample(i)
        op.validate(sale['groups'])
        assert a.period(i,PIN,*bundle((sale,pair,gap)))==sale['groups']
    # A present empty period remains a map of zeroes. It must not turn into
    # a missing observation or a different count of held-out periods.
    sale,pair,gap=sample(0)
    sale['groups']={k:summary([]) for k in sale['groups']}
    pair['outcome']['scan']=dict(rows=0,first_hour=0,first_approved=0,grades={},pools=0)
    pair['outcome']['groups']['approved']=dict(anchors=0,checks={k:dict(attempts=0,counts={}) for k in ('quarter','late')})
    gap['groups']['approved']={k:dict(n=0,missing={},visits={},original={}) for k in ('quarter','late')}
    sale['pair']=gap['source']=h(wire(pair))
    sale['gap']=h(wire(gap))
    actual=a.period(0,PIN,*bundle((sale,pair,gap)))
    assert a.combine([actual])==sale['groups'] and a.combine([]) is None
    op.validate(actual)
    rejecting(a.count,2_000_000_001)
    bad=subset_example()
    rejecting(a.groups,bad)
    rejecting(op.validate,bad)
    reports=0
    for n,missing in [(5,[]),(5,[1,2,4]),(5,[0,1]),(5,[2,3,4]),(10,[]),(10,[0,3,6,9]),(10,list(range(10)))]:
        inputs,total=aggregate(n,missing)
        verified=a.aggregate(PIN,h(wire(total)),wire(total),inputs)
        assert verified['missing']==missing
        reports+=1
    trials=0
    for target,where,value in [
        (0,['index'],True),(0,['pin'],'b'*64),(0,['groups','all','skipped'],False),
        (0,['groups','wrapped','unexpected'],4),(0,['groups','quarter_first','limited_backup'],0),
        (0,['groups','late_all','backup','sample'],0),(0,['groups','late_all','primary','test'],1),
        (0,['groups','late_first','n'],2),(0,['groups','other','fields','identity'],1.),
        (0,['groups','direct','skipped'],-1),(0,['groups','all','primary','raw'],0),
        (0,['groups','all','n'],False),(0,['groups','all','n'],999),
        (1,['end'],0),(1,['outcome','scan','rows'],1),
        (1,['outcome','scan','grades'],{'usable':7}),(1,['pin'],'f'*64),
        (2,['groups','approved','quarter','missing'],{'skipped_chart':1}),
        (2,['groups','approved','quarter','visits'],{'exact':2}),
        (2,['groups','approved','late','original'],{'absent':1}),
        (2,['groups','approved','late','visits'],{'later_quote':1}),
        (2,['pin'],'a'*64),(2,['index'],True)]:
        docs=sample(0)
        x=docs[target]
        for k in where[:-1]:x=x[k]
        x[where[-1]]=value
        docs[2]['source']=docs[0]['pair']=h(wire(docs[1]))
        docs[0]['gap']=h(wire(docs[2]))
        rejecting(a.period,0,PIN,*bundle(docs))
        trials+=1
    inputs,total=aggregate(5,[1])
    for k,value in [('inputs',list(reversed(total['inputs']))),('pin','d'*64),('missing',[True]),
                    ('early',total['fresh']),('fresh',None),('n',10),('extra',0)]:
        variant=wire({**total,k:value})
        rejecting(a.aggregate,PIN,h(variant),variant,inputs)
        trials+=1
    pins,raw=bundle(sample(0))
    rejecting(a.period,0,PIN,(pins[0],pins[2],pins[1]),raw)
    rejecting(a.period,0,PIN,pins,(raw[0]+b' ',*raw[1:]))
    rejecting(a.period,0,PIN,*bundle((sample(0)[0],sample(1)[1],sample(0)[2])))
    for wrong in (b'{"n":1,"n":1}',b'{"n":NaN}',b'{"n":1.0}'):rejecting(a.packet,wrong,h(wrong))
    return dict(period_checks=10,empty_period_separate=True,total_checks=reports,adverse_inputs=trials+8,subset_refused_by_both=True)

def command_examples():
    # Exercise both CLI entry points without opening any release directory.
    sandbox={}
    rows,total=aggregate(5,[])
    for i,(proof,raw) in enumerate(rows):
        for k,b in zip(('Sale','Pair','Gap'),raw):sandbox[f'{k}-{i}.json']=b
    sandbox['Total-5.json']=wire(total)
    class Dummy:
        def __init__(self,k=''):self.k=k
        def __truediv__(self,k):return Dummy(k)
        def resolve(self):return self
        def is_file(self):return self.k in sandbox
        def stat(self):return NS(st_size=len(sandbox[self.k]))
        def read_bytes(self):return sandbox[self.k]
        def exists(self):return self.is_file()
        def is_symlink(self):return False
    env=a.cli.__globals__
    old=env['LAB']
    try:
        env['LAB']=Dummy()
        x=a.cli(['one',PIN,'0',*rows[0][0]])
        assert x==dict(index=0,rows=7,skipped=4)
        parts=[','.join(r[0]) for r in rows]
        y=a.cli(['total',PIN,h(wire(total)),*parts])
        assert y==dict(periods=5,missing=[],early_verified=2,fresh_verified=3)
        rejecting(a.cli,['total',PIN,h(wire(total)),*parts[:-1],'missing'])
    finally:
        env['LAB']=old
    return dict(one=True,total=True,hidden_release_refused=True)
def main():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Requires Python 3.12 -I -B -S')
    op=operator()
    result=dict(operator=c.sha(c.OP),checker=c.sha(HERE/'verify.py'),test=c.sha(Path(__file__)),
                reference={k:c.sha(c.APP/k) for k in ('data/evidence.py','data/shrine.py','data/flow_continuity.py',
                                                     'data/gecko_window.py','agents/common.py','agents/proof.py','core/models.py')},
                probe=c.sha(HERE/'challenge.py'),arithmetic=arithmetic(op),clock=c.times(c.pure()),
                notes=notes(op),chronology=chronology(op),cli=command_examples(),
                scope='Pure staged functions and generated in-memory fixtures only',
                outcome='No sale, eligibility, request-count or historical attribution inference')
    raw=wire(result)
    name=HERE/('Evidence-'+result['operator'][:12]+'.json')
    if sys.argv[1:]==['record']:
        with name.open('xb') as f:f.write(raw)
    if sys.argv[1:]!=['dry']:assert name.read_bytes()==raw
    print(h(raw),result)
if __name__=='__main__':main()
