"""Independent PIP-85 replay. Python 3.12 -I -B -S check.py [record].
Only staged Python sources and public manifests are read. No application imports.
"""
import ast, hashlib, json, math, re, sys
from pathlib import Path
from dataclasses import asdict, dataclass, field, replace
from collections import defaultdict, Counter
from decimal import Decimal
from types import SimpleNamespace
from itertools import product
from copy import deepcopy

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
OLD=LAB/'entry_clock'/'boundary3'/'scratch'
NEW=LAB/'pool_proof'/'v1'/'scratch'
FILES=(OLD.parents[1]/'Trial-3.json',NEW.parent/'Trial.json')
PIN=('0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae',
     'd60490f9fd08bc00bc914dba502e5322be12548d2c2beba007198a2ed273be3f')
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def scope():
    assert tuple(map(sha,FILES))==PIN
    ms=[json.loads(p.read_bytes()) for p in FILES]
    sizes=[]
    for m,s in zip(ms,[OLD,NEW],strict=True):
        py={f.relative_to(s).as_posix():sha(f) for f in s.rglob('*.py')}
        assert py=={k:v for k,v in m.items() if k.endswith('.py')}
        sizes.append(len(py))
    a,b=ms
    assert (len(a),len(b))==(330,331)
    assert set(a)-set(b)==set() and set(b)-set(a)=={'tests/test_pool_binding.py'}
    delta=sorted(k for k in b if b[k]!=a.get(k))
    assert delta==['data/feeds.py','tests/test_feeds.py','tests/test_large_report.py','tests/test_pool_binding.py']
    return dict(manifests=PIN,files=list(map(len,ms)),python_rehashed=sizes,
                nonpython_by_manifest_only=len(b)-sizes[1],changed_or_added=delta)

# A local component for pure unit tests, avoiding installed package imports.
# Base58 alphabet and decoded length are checked for strings of 32–44 characters.
class Pubkey:
    @staticmethod
    def from_string(value):
        alpha='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
        n=0
        for x in value:
            n=58*n+alpha.index(x)
        if (n.bit_length()+7)//8+len(value)-len(value.lstrip('1'))!=32:
            raise ValueError('wrong size')
        return value

def load(s):
    d=dict(__name__=__name__,json=json,re=re,math=math,hashlib=hashlib,
           dataclass=dataclass,field=field,replace=replace,asdict=asdict,
           defaultdict=defaultdict,Decimal=Decimal,Pubkey=Pubkey)
    def select(rel,keys):
        names=set(keys.split())
        body=ast.parse('from __future__ import annotations').body
        for n in ast.parse((s/rel).read_bytes()).body:
            name=getattr(n,'name',None)
            if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
                name=n.targets[0].id
            if name in names and isinstance(n,(ast.Assign,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                names.remove(name)
                body.append(n)
        if names:raise AssertionError((rel,names))
        exec(compile(ast.Module(body,[]),rel,'exec'),d)
    select('core/models.py','ROLE_NAMES AGENTS VETOES APPROVALS MAX_AGE Candidate Decision')
    select('agents/common.py','fresh number missing vote')
    select('agents/proof.py','count recent_sale')
    select('agents/risk.py','MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues rug_guard')
    select('data/market_checks.py','mint_address')
    select('data/feeds.py','MINT SPL SPL_2022 _num _map _rows _address _pool _contract_ok _concentration _audit _FULL_REPORT_BYTES _decode_report _only_keys _nonfinite _finite_float')
    select('core/voting_engine.py','valid tally')
    select('core/storage.py','fingerprint')
    select('agents/strength.py','MARKET ORIGINAL REQUIRED WARNINGS History Point warning identity point usable marks holders qualified')
    select('core/market_history.py','required digest evidence histories verify_history')
    return d

# Generated placeholders only. These are never used for a network or account lookup.
A,P,Q,W,T,V=(c*44 for c in 'ABCDEF')
def market():
    return dict(pubkey=P,mintA=A,mintB=Q,liquidityA=V,
                liquidityAAccount=dict(owner=P,mint=A),liquidityBAccount=dict(mint=Q),
                lp=dict(lpLockedPct=100,lpLockedUSD=50000,lpUnlocked=0))
def candidate(d,t=10000):
    return d['Candidate'](mint=A,symbol='SYNTH',observed_at=t,price=1.0,pair=P,quote_mint=Q,
                          age_minutes=90,liquidity_usd=50000,dex_id='pumpswap',
                          seller_wallets=2,flow_at=t,sale_at=t)
def owners(size=10,peak=1):
    return [dict(owner=P,address=V,pct=20)]+[dict(owner='G'*43+ch,pct=peak if i==0 else 1)
           for i,ch in enumerate('ABCDEFGHJKLM'[:size])]
def audit(d,t,rows,own):
    report=dict(mint=A,markets=rows,topHolders=own,creator=T,tokenProgram=d['SPL'],score_normalised=0,
                token=dict(isInitialized=True,supply=100000,mintAuthority=None,freezeAuthority=None),
                rugged=False,risks=[])
    raw=bytearray(json.dumps(report,allow_nan=False).encode())
    return d['_audit'](candidate(d,t),d['_decode_report'](raw,A),t)

def guard_vote(d,c):
    # The staged risk vote is pure and has no suspension points.
    try:
        d['rug_guard'](SimpleNamespace(token=c,now=c.audit_at)).send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError('unexpected asynchronous dependency')

def window(d,*,suppress=False,size=10):
    # A fault-free refusal is an eligible historical point. All prior ballots skip.
    # Feed journal entries through the original evidence and vote consistency checks.
    rows=[]
    altered=market()
    del altered['mintB']
    samples=[audit(d,10000,[altered],owners(size=size)),audit(d,10300,[market()],owners()),
             audit(d,10600,[market()],owners(peak=2))]
    if suppress:
        samples=[replace(c,top10_pct=None,largest_pct=None) if c.lp_locked_pct is None else c for c in samples]
    d['open_index']=lambda unused:set()
    d['journal']=lambda unused,at:iter(reversed(rows))
    def pack(c,cycle):
        votes=[guard_vote(d,c) if name=='RUG_GUARD' else d['vote'](name,False,80,'synthetic review')
               for name in d['AGENTS']]
        tally=d['tally'](votes)
        assert not tally.faults and not tally.approved
        return dict(approved=False,entered=False,action='skip',amount=0.0,event='skip',cycle=cycle,
                    at=c.audit_at,mint=c.mint,symbol=c.symbol,price=c.price,source=c.source,
                    evidence=asdict(c),evidence_hash=d['fingerprint'](asdict(c)),
                    roster=d['MARKET'],reference_only=False,faults=[],yes=tally.yes,
                    votes=votes,vetoes=list(tally.vetoes))
    for i,c in enumerate(samples[:2],1):
        rows.append(pack(c,i))
    curr=samples[-1]
    h=d['histories'](None,[curr],3,10600)[A]
    receipt=pack(curr,3)|dict(market_at=10600,market_hash=d['digest'](h))
    rows.append(receipt)
    assert d['verify_history'](None,curr,receipt,10600)==h
    ctx=SimpleNamespace(token=curr,market=h,now=10600,reference_only=False)
    assert d['usable'](ctx) and len(h.previous)==2 and guard_vote(d,curr)['vote']=='YES'
    voter=d['holders'](ctx)
    return dict(first_issues=d['rug_issues'](samples[0],10000),
                top10=[c.top10_pct for c in samples],largest=[c.largest_pct for c in samples],
                locks=[c.lp_locked_pct for c in samples],holder_vote=voter['vote'],
                details=voter['reason'],synthetic_history_verified=True,prior_decisions='skipped',
                final_decision='synthetic skip, risk and holder votes evaluated separately')


ABSENT=object()
EMPTY=(None,None)
def variant(m,key,x):
    v=m.copy()
    if x is ABSENT:
        v.pop(key,None)
    else:
        v[key]=x
    return v
def fixtures(c):
    # Cross product over both identities and independent account evidence, plus targeted corruptions.
    base=market()
    rev=dict(base,mintA=Q,mintB=A,liquidityB=V,
             liquidityAAccount={'mint':Q},liquidityBAccount={'owner':P,'mint':A})
    del rev['liquidityA']
    values=[A,Q,P,W,ABSENT,None,'',[],{},True,123,' '+Q,Q+' ',[A],{'mint':Q}]
    details=[ABSENT,None,{},dict(owner=P),dict(mint=A,owner=P),dict(mint=Q),dict(mint=W),
             dict(mint=[]),dict(mint=None),[],True,'invalid']
    for a,b,aa,bb in product(values,values,details,details):
        row=variant(variant(base,'mintA',a),'mintB',b)
        row=variant(variant(row,'liquidityAAccount',aa),'liquidityBAccount',bb)
        yield 'cross',c,[row]
    for m in (base,rev):
        for row in (m,{},dict(pubkey=P),dict(m,mintA=[]),dict(m,mintB=[Q]),dict(pubkey=P,mintA=W,mintB=T),
                    dict(m,pubkey=V),dict(m,pubkey=[P]),None,True,2,'bad',[]):
            yield 'duplicate_or_unrelated',c,[row,m]
            yield 'duplicate_or_unrelated',c,[m,row]
        for key in ('mint','pair','quote_mint'):
            for x in values+[A[:32],'1'*44,'0'*44,'ß'*32,'X'*45,0.0]:
                if x is not ABSENT:
                    yield 'candidate',replace(c,**{key:x}),[m]
        for key in ('pubkey','liquidityA','liquidityB','lp'):
            for x in values:
                yield 'market_field',c,[variant(m,key,x)]
        for key in ('lpLockedPct','lpLockedUSD','lpUnlocked'):
            for x in (ABSENT,None,True,0,1,0.01,98,99,100,101,120,-1,'nan','INF','',{},[],10**330,'100','1e999','0.001'):
                yield 'numeric',c,[dict(m,lp=variant(m['lp'],key,x))]
        for moment in (-1,0,1):
            more=[dict(pubkey=W)]*1450
            data=more+[m] if moment==-1 else [m]+more
            if moment==1:data.append(dict(pubkey=P))
            yield 'long',c,data
    for value in (None,0,True,{},'bad',[],[None],[{}],[[base]],base):
        yield 'container',c,value

def count_matrix(ds):
    c=candidate(ds[0])
    assert all(d['mint_address'](x) for d in ds for x in [A,P,Q,W,T,V])
    counts=Counter()
    groups=Counter()
    for family,c,rows in fixtures(c):
        saved=deepcopy(rows)
        x,y=(d['_pool'](c,rows) for d in ds)
        assert rows==saved
        # Outcomes are compared as full tuples. A different percentage, owner,
        # address or an extra vault exemption would all fail this assertion.
        assert y==EMPTY or x==y
        assert y[1] is None or y[0]==100
        if y!=EMPTY:
            groups['retained_with_vault' if y[1] else 'retained_without_vault']+=1
        elif x!=EMPTY:
            groups['withdrawn_with_vault' if x[1] else 'withdrawn_without_vault']+=1
        else:
            groups['both_unknown']+=1
        counts[family]+=1
    assert all(groups[k] for k in ['retained_with_vault','retained_without_vault',
                                   'withdrawn_with_vault','withdrawn_without_vault','both_unknown'])
    return dict(cases=sum(counts.values()),families=dict(counts),outcomes=dict(groups),
                more_permissive=0,input_changes=0)

def audit_matrix(ds):
    counts=Counter()
    variants=[market(),dict(market(),mintB=W),dict(market(),liquidityBAccount=dict(mint=A)),
              variant(market(),'mintB',ABSENT),dict(market(),lp=None),
              dict(market(),lp=dict(lpLockedPct=99,lpLockedUSD=10,lpUnlocked=1)),
              variant(market(),'liquidityAAccount',ABSENT)]
    for first,other,n,peak in product(variants,[None,dict(pubkey=P),market(),dict(pubkey=W)],
                                      [8,9,10,12],[0,1,2,10,10.01,100]):
        rows=[first] if other is None else [first,other]
        cs=[audit(d,10000,rows,owners(n,peak)) for d in ds]
        vote=[guard_vote(d,c)['vote'] for d,c in zip(ds,cs,strict=True)]
        assert vote!=['NO','YES']
        # Each staged module has an independently compiled dataclass.
        assert cs[1].lp_locked_pct is None or asdict(cs[0])==asdict(cs[1])
        if cs[1].lp_locked_pct is None:assert vote[1]=='NO'
        counts[' to '.join(vote)]+=1
    for d in ds:
        for raw in ('{"mint":"S","mint":"S"}','{"mint":"S","markets":[{"mintA":"x","mintA":"y"}]}',
                    '{"mint":"S","markets":NaN}','{"mint":"S","markets":1e9999}',
                    '{"mint":"X","markets":[]}'):
            try:d['_decode_report'](bytearray(raw.encode()),'S')
            except ValueError:continue
            raise AssertionError('bad report accepted')
    return dict(cases=sum(counts.values()),risk_vote=dict(counts),bad_json_or_report_rejected_each=5)
def syntax_diff():
    paths=[p/'data'/'feeds.py' for p in (OLD,NEW)]
    prefix=b'def _pool(c: Candidate, markets):\n'
    tail=b'    lp = _map(market.get("lp"))'
    parts=[p.read_bytes().split(prefix) for p in paths]
    assert len(parts[0])==len(parts[1])==2 and parts[0][0]==parts[1][0]
    old,new=[x[1].split(tail) for x in parts]
    assert len(old)==len(new)==2 and old[1]==new[1]
    assert new[0]==(NEW.parent/'guard.inc').read_bytes()
    def tests(p):
        syntax=ast.parse(p.read_bytes())
        funcs=[n for n in ast.walk(syntax) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name.startswith('test_')]
        checks=[ast.dump(n) for n in ast.walk(syntax) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr.startswith('assert')]
        return [f.name for f in funcs],checks
    count={}
    for f in ('tests/test_feeds.py','tests/test_large_report.py'):
        names,checks=tests(OLD/f)
        assert (names,checks)==tests(NEW/f)
        count[f]=dict(test_functions=len(names),assert_calls=len(checks))
    added='tests/test_pool_binding.py'
    assert (NEW/added).read_bytes()==(NEW.parent/'test_pool_binding.py').read_bytes()
    more=tests(NEW/added)
    return dict(identical_prefix_and_suffix=True,common_lp_and_vault_suffix_sha256=hashlib.sha256(tail+new[1]).hexdigest(),
                unchanged_test_names_and_assertions=count,additional_test_functions=len(more[0]),new_assert_sites=len(more[1]))
def outcomes(ds):
    runs={}
    for size in (10,9):
        rows={key:window(d,suppress=masked,size=size) for key,d,masked in (
            ('before',ds[0],False),('v1',ds[1],False),('proposed_unknown_fields_model',ds[1],True))}
        assert [v['holder_vote'] for v in rows.values()]==['NO','YES','NO']
        runs[str(size)+'_nonvault_owners_first']=rows
    return runs

def main():
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Use Python 3.12 -I -B -S')
    report=scope()
    ds=list(map(load,[OLD,NEW]))
    out=dict(scope=report,syntax=syntax_diff(),pools=count_matrix(ds),audits=audit_matrix(ds),
             history=outcomes(ds),checker=sha(Path(__file__)),status='PIP-85 v1 hold for holder-history effect')
    payload=(json.dumps(out,indent=2,sort_keys=True)+'\n').encode()
    receipt=HERE/'V1.json'
    if sys.argv[1:]==['record']:
        with receipt.open('xb') as f:f.write(payload)
    elif sys.argv[1:]==['dry']:
        print(payload.decode())
        return
    assert receipt.read_bytes()==payload
    print('Verified',sha(receipt))
if __name__=='__main__':
    main()

