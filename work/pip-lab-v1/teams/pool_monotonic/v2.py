"""PIP-85 V2. Run Python 3.12 -I -B v2.py. Synthetic, no application imports."""
from pathlib import Path
from copy import deepcopy
from dataclasses import asdict,replace
from collections import Counter
from itertools import product
import ast,hashlib,importlib.util,json,sys
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def local(name,file,pin):
    path=HERE/file
    assert sha(path)==pin
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod
    spec.loader.exec_module(mod)
    return mod
def no_network(name,args):
    if name.startswith('socket.') or name.startswith('subprocess.'):
        raise RuntimeError('local arithmetic only')
sys.addaudithook(no_network)
from solders.pubkey import Pubkey
import solders
ref=local('reference','check.py','3cdbda50967dedb51ac69b80ec45903a8b9b7529e919545ba5bffea31d9373dc')
V2=ref.NEW.parents[1]/'v2'/'scratch'
V2_PIN='a45bf0b046205933d855ea71befc3ec26c39fbe77a4f0181ba2fad3064df53c2'
FEED_PIN='ef86188145df33d739e4d31745d6c7dcee2ac8a2594d96a9c8d1e22d3cf997b4'
A,P,T,W=ref.A,ref.P,ref.T,ref.W

def static(stage,manifest_pin,feed_pin):
    manifest=stage.parent/'Trial.json'
    assert sha(manifest)==manifest_pin and sha(stage/'data/feeds.py')==feed_pin
    m=json.loads(manifest.read_bytes())
    prev=json.loads(ref.FILES[0].read_bytes())
    py={f.relative_to(stage).as_posix():sha(f) for f in stage.rglob('*.py')}
    assert py=={k:v for k,v in m.items() if k.endswith('.py')}
    diff=sorted(k for k in set(prev)|set(m) if prev.get(k)!=m.get(k))
    assert [k for k in diff if not k.startswith('tests/')]==['data/feeds.py']
    def functions(root):
        nodes=ast.parse((root/'data/feeds.py').read_bytes()).body
        return {n.name:ast.dump(n) for n in nodes if isinstance(n,ast.FunctionDef)},[
            ast.dump(n) for n in nodes if not isinstance(n,ast.FunctionDef)]
    (old,a),(new,b)=map(functions,[ref.OLD,stage])
    assert a==b
    changes=sorted(k for k in set(old)|set(new) if old.get(k)!=new.get(k))
    return dict(pin=manifest_pin,feeds=feed_pin,python_hashed=len(py),non_python_by_manifest=len(m)-len(py),
                changed_files=diff,functions_changed=changes)
def constant(stage,file,name):
    [node]=[n for n in ast.parse((stage/file).read_bytes()).body if isinstance(n,ast.Assign)
            and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name]
    return ast.literal_eval(node.value)
def load(stage):
    d=ref.load(stage)
    d.update(Pubkey=Pubkey,ASSOCIATED=constant(stage,'live/routes.py','ASSOCIATED'),
             USDC=constant(stage,'live/tokens.py','USDC'),WSOL=constant(stage,'live/tokens.py','WSOL'))
    return d
def reserve(d,mint,program,pool=P):
    # Independent call path. Use the standard program address derivation, not
    # the candidate's get_associated_token_address helper.
    seeds=[bytes(Pubkey.from_string(x)) for x in (pool,program,mint)]
    return str(Pubkey.find_program_address(seeds,Pubkey.from_string(d['ASSOCIATED']))[0])

def sample(d,program,quote,reverse,stamp=10000,peak=1,n=10,vault_pct=2):
    c=replace(ref.candidate(d,stamp),quote_mint=quote,token_program='')
    owner=reserve(d,A,program)
    counter=reserve(d,quote,d['SPL'])
    first,second=('B','A') if reverse else ('A','B')
    m=dict(pubkey=P,lp=dict(lpLockedPct=100,lpLockedUSD=10000,lpUnlocked=0))
    for role,mint,key in [(first,A,owner),(second,quote,counter)]:
        m['mint'+role]=mint
        m['liquidity'+role]=key
        m['liquidity'+role+'Account']=dict(owner=P,mint=mint)
    holders=ref.owners(size=n,peak=peak)
    holders[0].update(address=owner,pct=vault_pct)
    raw=dict(mint=A,topHolders=holders,markets=[m],tokenProgram=program,score_normalised=0,
             creator=T,rugged=False,risks=[],token_extensions=dict(nonTransferable=False),
             token=dict(isInitialized=True,supply=100000,mintAuthority=None,freezeAuthority=None))
    return c,raw
def audit(d,c,raw):
    data=json.dumps(raw,allow_nan=False)
    obj=d['_decode_report'](bytearray(data.encode()),c.mint)
    out=d['_audit'](c,obj,c.observed_at)
    assert obj==raw and out.audit_at==c.observed_at
    return out
def alter(raw,mode,backwards=False):
    r=deepcopy(raw)
    m=r['markets'][0]
    b,q=('B','A') if backwards else ('A','B')
    h=r['topHolders']
    if mode in ('complete','steady'):pass
    elif mode=='missing_counter_mint':del m['mint'+q]
    elif mode=='duplicate':r['markets'].append(dict(pubkey=P))
    elif mode=='bad_reserve':m['liquidity'+b]=T
    elif mode=='bad_owner':m['liquidity'+b+'Account']['owner']=W
    elif mode=='bad_mint':m['liquidity'+b+'Account']['mint']=W
    elif mode=='omitted_reserve':del m['liquidity'+b]
    elif mode=='omitted_account':del m['liquidity'+b+'Account']
    elif mode=='omitted_owner':del m['liquidity'+b+'Account']['owner']
    elif mode=='omitted_account_mint':del m['liquidity'+b+'Account']['mint']
    elif mode=='omitted_quote_reserve':del m['liquidity'+q]
    elif mode=='partial_99':m['lp'].update(lpLockedPct=99,lpUnlocked=1)
    elif mode=='holder_no_address':del h[0]['address']
    elif mode=='holder_wrong_owner':h[0]['owner']=T
    elif mode=='other_pool_account':h.append(dict(owner=P,address=T,pct=2))
    elif mode=='without_vault_row':h.pop(0)
    elif mode=='no_vault_metadata_or_row':
        h.pop(0)
        del m['liquidity'+b]
        del m['liquidity'+b+'Account']
    else:raise ValueError(mode)
    return r

MODES=('steady','complete','missing_counter_mint','duplicate','bad_reserve','bad_owner','bad_mint',
       'omitted_reserve','omitted_account','omitted_owner','omitted_account_mint','omitted_quote_reserve',
       'partial_99','holder_no_address','holder_wrong_owner','other_pool_account','without_vault_row',
       'no_vault_metadata_or_row')
def replay(d,mode,program,quote,reverse,size=10,pct=2):
    def synthetic(d,t,unused_rows,unused_owners):
        c,r=sample(d,program,quote,reverse,t,peak=2 if t==10600 and mode!='steady' else 1,
                   n=size if t==10000 else 10,vault_pct=pct)
        return audit(d,c,alter(r,mode,reverse) if t==10000 else r)
    original=ref.audit
    try:
        ref.audit=synthetic
        return ref.window(d)
    finally:
        ref.audit=original
def timeline(ds,tags):
    config=list(product(['SPL','SPL_2022'],['USDC','WSOL'],[False,True]))
    result={}
    for mode in MODES:
        row={}
        for d,name in zip(ds,tags,strict=True):
            signatures=set()
            for p,q,rev in config:
                run=replay(d,mode,d[p],d[q],rev)
                signatures.add((run['holder_vote'],run['locks'][0],run['top10'][0],run['largest'][0]))
            assert len(signatures)==1,(mode,name,signatures)
            row[name]=list(signatures.pop())
        result[mode]=row
    return result


def fixed_matrix(before,d,*,later=False):
    counts=Counter()
    votes=Counter()
    def prove(family,c,r,expected):
        cp=deepcopy(r)
        x=before['_pool'](c,r.get('markets'))
        y=d['_pool'](c,r.get('markets'),program=r.get('tokenProgram'))
        assert y==ref.EMPTY or x==y
        old=audit(before,c,r)
        new=audit(d,c,r)
        assert r==cp
        vector=new.lp_locked_pct,new.top10_pct,new.largest_pct
        assert vector==expected,(family,vector,expected)
        assert new.lp_locked_pct is None or new.lp_locked_pct==old.lp_locked_pct
        assert ((new.top10_pct,new.largest_pct)==(None,None) or
                (new.top10_pct,new.largest_pct)==(old.top10_pct,old.largest_pct))
        assert replace(new,lp_locked_pct=old.lp_locked_pct,largest_pct=old.largest_pct,
                       top10_pct=old.top10_pct)==old
        a,b=(ref.guard_vote(dd,tok)['vote'] for dd,tok in ((before,old),(d,new)))
        assert (a,b)!=('NO','YES')
        counts[family]+=1
        votes[a+' to '+b]+=1
    deny=(None,None,None)
    clean=(100,10,1)
    unknown=(100,None,None)
    kept=(100,11,2)
    def remove(m,side,how):
        k='liquidity'+side
        a=k+'Account'
        if how==1:del m[k]
        if how==2:m[k]=None
        if how==3:del m[a]
        if how==4:m[a]=None
        if how==5:del m[a]['owner']
        if how==6:del m[a]['mint']
        if how==7:m[a]={}
        if how==8:
            del m[a]
            del m[k]
    for p,q,rev in product(['SPL','SPL_2022'],['USDC','WSOL'],[False,True]):
        program=d[p]
        other=d['SPL_2022' if p=='SPL' else 'SPL']
        c,r=sample(d,program,d[q],rev)
        b,z=('B','A') if rev else ('A','B')
        prove('valid_program',replace(c,token_program=program),r,clean)
        prove('wrong_program',replace(c,token_program=other),r,deny)
        for x in (None,False,[],{},'invalid',other):
            prove('wrong_program',c,dict(r,tokenProgram=x),deny)
        blank=deepcopy(r)
        del blank['tokenProgram']
        prove('wrong_program',c,blank,deny)
        for base,quote in product(range(9),repeat=2):
            patch=deepcopy(r)
            m=patch['markets'][0]
            remove(m,b,base)
            remove(m,z,quote)
            prove('partial_or_complete',c,patch,clean if base==0 else (unknown if later else kept))
            patch['topHolders'].pop(0)
            prove('no_pool_holder',c,patch,clean)
        for side,opposite,mint,pr in ((b,z,A,program),(z,b,d[q],d['SPL'])):
            k='liquidity'+side
            m=r['markets'][0]
            for x in (A,P,d[q],T,m['liquidity'+opposite],reserve(d,mint,pr,W),'',[],{},False,'1'*44):
                patch=deepcopy(r)
                patch['markets'][0][k]=x
                prove('reserve_conflict',c,patch,deny)
            for x in ('malformed',[],0,False,dict(owner=None),dict(mint=None),dict(mint=[]),
                      dict(owner=[]),dict(owner=T),dict(mint=T)):
                patch=deepcopy(r)
                patch['markets'][0][k+'Account']=x
                prove('metadata_conflict',c,patch,deny)
        for mode in ('duplicate','missing_counter_mint','bad_mint','bad_owner','bad_reserve'):
            patch=alter(r,mode,rev)
            patch['rugged']=True
            patch['token']['freezeAuthority']=W
            prove('preserve_warnings',c,patch,deny)
            out=audit(d,c,patch)
            assert out.contract_safe is False and out.freeze_disabled is False
        for mode in ('holder_no_address','holder_wrong_owner','other_pool_account'):
            prove('holder_conflict',c,alter(r,mode,rev),unknown if later else kept)
        for pct in (0,98,99):
            patch=alter(r,'partial_99',rev)
            patch['markets'][0]['lp']['lpLockedPct']=pct
            prove('partial_lock',c,patch,(pct,None,None) if later else (pct,11,2))
            patch['topHolders'].pop(0)
            prove('partial_lock_without_pool',c,patch,(pct,10,1))
        for x in (None,False,{},[],r['topHolders'][:3],r['topHolders']+[r['topHolders'][0]]):
            prove('invalid_holders',c,dict(r,topHolders=x),unknown)
        for x in (False,0,-2,None,'NaN',{},[],101):
            patch=deepcopy(r)
            patch['topHolders'][0]['pct']=x
            prove('invalid_vault_amount',c,patch,unknown)
        for x in (None,[],True,'NaN',-1,101):
            patch=deepcopy(r)
            patch['markets'][0]['lp']['lpLockedPct']=x
            prove('invalid_percentage',c,patch,deny)
        # Another venue does not inherit the PumpSwap-specific derivations or holder test.
        for mode in ('omitted_owner','bad_owner','omitted_reserve','holder_wrong_owner'):
            prove('other_venue',replace(c,dex_id='raydium'),alter(r,mode,rev),kept)
    return dict(cases=sum(counts.values()),families=dict(counts),guard_votes=dict(votes),
                newly_permissive_locks=0,newly_permissive_risk_votes=0,non_lock_holder_fields_changed=0)

PROBLEM=('omitted_reserve','omitted_account','omitted_owner','omitted_account_mint','partial_99',
         'holder_no_address','holder_wrong_owner','other_pool_account')
def record(payload,p):
    raw=(json.dumps(payload,sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1:]==['record']:
        with p.open('xb') as f:f.write(raw)
    if sys.argv[1:]==['dry']:
        print(payload['fixed'])
        return
    assert p.read_bytes()==raw
    print('Verified',sha(p))
def main():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Use Python 3.12 -I -B')
    ref.scope()
    info=static(V2,V2_PIN,FEED_PIN)
    assert info['functions_changed']==['_audit','_pool']
    ds=list(map(load,[ref.OLD,ref.NEW,V2]))
    cases=timeline(ds,['before','v1','v2'])
    for mode in ('duplicate','missing_counter_mint'):
        assert [cases[mode][k][0] for k in ('before','v1','v2')]==['NO','YES','NO']
    assert all(cases[mode]['v2'][0]=='YES' for mode in PROBLEM)
    assert cases['steady']['v2'][0]=='YES' and cases['complete']['v2'][0]=='NO'
    extras={}
    for n in (9,10):
        runs=[replay(d,'missing_counter_mint',d['SPL'],d['USDC'],False,n,20) for d in ds]
        assert [r['holder_vote'] for r in runs]==['NO','YES','NO']
        extras[str(n)]=runs[-1]
    result=dict(stage=info,checker=sha(Path(__file__)),prior=sha(HERE/'V1.json'),
                fixed=fixed_matrix(ds[0],ds[-1]),history=cases,history_trials_per_version=len(MODES)*8,
                timeline_columns=['last_holder_vote','initial_lock','initial_top10','initial_largest'],
                missing_counter_mint_20pct_by_nonvault_count=extras,unsupported_baselines=PROBLEM,
                solders=solders.__version__,verdict='hold for mixed holder populations')
    record(result,HERE/'V2.json')
if __name__=='__main__':main()
