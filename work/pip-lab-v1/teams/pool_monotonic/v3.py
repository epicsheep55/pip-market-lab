"""Independent PIP-85 v3 replay. Python 3.12 -I -B v3.py."""
from pathlib import Path
import ast,hashlib,importlib.util,json,sys
from copy import deepcopy
from collections import Counter
from itertools import product
HERE=Path(__file__).resolve().parent
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(HERE/'v2.py')=='6f992c9ec4b56a92cadbd9636d88a1768a6fe7ee0724f29c72846ca6be15fb33'
spec=importlib.util.spec_from_file_location('older',HERE/'v2.py')
m=importlib.util.module_from_spec(spec)
sys.modules['older']=m
spec.loader.exec_module(m)
ref=m.ref
V3=m.V2.parents[1]/'v3'/'scratch'
PIN='003cc51bb4434cd16a8d0826445d2a75e1ab27b785f15a6d6aa81f2ee2a62c62'
FEEDS='2bb7f35fb5b831f20030ffee995ad48213dc210ae26d11c1603fba833e9e91bd'
def load():
    d=m.load(V3)
    [n]=[n for n in ast.parse((V3/'data/feeds.py').read_bytes()).body if isinstance(n,ast.FunctionDef) and n.name=='_holder_totals']
    exec(compile(ast.Module([n],[]),'holder_totals','exec'),d)
    return d


def fixed_rows(before,d):
    # Replay the original 32,834 malformed and conflicting cases with the
    # staged USDC constant and a synthetic, program-matched base reserve.
    fallback=ref.Q,ref.V
    groups=Counter()
    try:
        ref.Q=d['USDC']
        ref.V=m.reserve(d,ref.A,d['SPL'])
        for _,c,rows in ref.fixtures(ref.candidate(d)):
            old=before['_pool'](c,rows)
            new=d['_pool'](c,rows,program=d['SPL'])
            assert new==ref.EMPTY or old==new
            groups['unknown_both' if old==ref.EMPTY else 'removed' if new==ref.EMPTY else 'unchanged']+=1
    finally:
        ref.Q,ref.V=fallback
    assert sum(groups.values())==32834 and groups['unchanged']>0 and groups['removed']>0
    return dict(cases=sum(groups.values()),results=dict(groups),newly_permissive=0)

def touches(d):
    # Put an extra claimant before and after an exact eligible vault.
    seen=Counter()
    for p,q,rev in product(['SPL','SPL_2022'],['USDC','WSOL'],[False,True]):
        c,r=m.sample(d,d[p],d[q],rev)
        key=r['topHolders'][0]['address']
        for address,owner in product([key,m.T,None,[],False,{}],[m.P,m.T,None,[],False,{}]):
            if owner!=m.P and address!=key:continue
            for insert in (0,len(r['topHolders'])):
                row=deepcopy(r)
                row['topHolders'].insert(insert,dict(owner=owner,address=address,pct=1))
                hit=m.audit(d,c,row)
                assert (hit.largest_pct,hit.top10_pct)==(None,None)
                assert ref.guard_vote(d,hit)['vote']=='NO'
                seen['before' if insert==0 else 'after']+=1
    return dict(cases=sum(seen.values()),unknown_concentration=dict(seen))

BOUNDARY=('quote_reserve','omitted_quote_reserve','pool','base_mint','quote_mint',
          'wrong_mint','null_mint','typed_wrong_mint','vault_wrong_mint')
def challenge(d,p,q,reverse,mode):
    def synthetic(d,t,unused_rows,unused_owners):
        c,r=m.sample(d,d[p],d[q],reverse,t,peak=2 if t==10600 else 1)
        if t==10000:
            mkt=r['markets'][0]
            qb='liquidityA' if reverse else 'liquidityB'
            addresses=dict(quote_reserve=mkt[qb],omitted_quote_reserve=mkt[qb],
                           pool=m.P,base_mint=m.A,quote_mint=d[q])
            extra=dict(owner=m.T,address=addresses.get(mode,m.W),pct=2)
            if mode=='omitted_quote_reserve':del mkt[qb]
            if mode in ('wrong_mint','null_mint','typed_wrong_mint'):
                extra['mint']={'wrong_mint':d[q],'null_mint':None,'typed_wrong_mint':[]}[mode]
            if mode=='vault_wrong_mint':
                r['topHolders'][0]['mint']=d[q]
            else:r['topHolders'].append(extra)
        return m.audit(d,c,r)
    original=ref.audit
    try:
        ref.audit=synthetic
        return ref.window(d)
    finally:ref.audit=original

def boundaries(d):
    result={}
    for mode in BOUNDARY:
        observed=set()
        for p,q,rev in product(['SPL','SPL_2022'],['USDC','WSOL'],[False,True]):
            run=challenge(d,p,q,rev,mode)
            observed.add((run['holder_vote'],run['locks'][0],run['top10'][0],run['largest'][0]))
        assert len(observed)==1
        result[mode]=list(observed.pop())
    return result

def test_scope(stage):
    def summary(p):
        tree=ast.parse(p.read_bytes())
        tests=[n.name for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))
               and n.name.startswith('test_')]
        checks=Counter(ast.unparse(n) for n in ast.walk(tree) if isinstance(n,ast.Call)
                        and isinstance(n.func,ast.Attribute) and n.func.attr.startswith('assert'))
        return tests,checks
    result={}
    for name in ('test_feeds.py','test_large_report.py','test_connected_paths.py'):
        a,b=summary(ref.OLD/'tests'/name)
        x,y=summary(stage/'tests'/name)
        assert a==x
        result[name]=dict(existing_tests=len(a),before=sum(b.values()),after=sum(y.values()),
                          removed_assertions=list((b-y).elements()),new_assertions=list((y-b).elements()))
    additions=summary(stage/'tests'/'test_pool_binding.py')
    result['pool_binding_added_tests']=len(additions[0])
    return result
def main():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Use Python 3.12 -I -B')
    ref.scope()
    scope=m.static(V3,PIN,FEEDS)
    assert scope['functions_changed']==['_audit','_holder_totals','_pool']
    assert sha(HERE/'V2.json')=='0d6f2a934bba53ccc01ade9a6f99555805112c848ce5807799d8e1192a98a6dd'
    before,d=m.load(ref.OLD),load()
    cases={k:v['v3'] for k,v in m.timeline([d],['v3']).items()}
    assert all(cases[name][0]=='NO' and cases[name][2:]==[None,None] for name in m.PROBLEM)
    assert cases['steady'][0]=='YES' and all(v[0]=='NO' for k,v in cases.items() if k!='steady')
    previous=boundaries(before)
    observed=boundaries(d)
    assert observed==previous
    assert all(v[0]=='YES' for k,v in observed.items() if k!='vault_wrong_mint')
    result=dict(stage=scope,checker=sha(Path(__file__)),prior=sha(HERE/'V2.json'),
                history=cases,history_windows=len(cases)*8,triggered_rows=touches(d),
                fixed=m.fixed_matrix(before,d,later=True),pool_matrix=fixed_rows(before,d),
                timeline_columns=['last_holder_vote','initial_lock','initial_top10','initial_largest'],
                boundary_cases=observed,boundary_windows_per_stage=len(observed)*8,baseline_same=True,
                quote_conflict_example=challenge(d,'SPL','USDC',False,'quote_reserve'),
                tests=test_scope(V3),verdict='named V3 checks passed, retain hold for known quote accounts and foreign mint labels')
    m.record(result,HERE/'V3.json')
if __name__=='__main__':main()
