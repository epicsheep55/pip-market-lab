"""PIP-92 local synthetic challenge. Does not import application or operator modules."""
import ast,hashlib,itertools,json,re,sys
from pathlib import Path
from collections import Counter
from types import SimpleNamespace
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
APP=LAB/'pool_proof/review/scratch'
OP=LAB/'sale_readings/observe.py'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def select(d,p,keys):
    needed=set(keys.split())
    body=ast.parse('from __future__ import annotations').body
    for n in ast.parse(p.read_bytes()).body:
        if isinstance(n,ast.FunctionDef):label=n.name
        elif isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name):label=n.targets[0].id
        else:continue
        if label in needed:
            needed.remove(label)
            body.append(n)
    assert not needed,needed
    exec(compile(ast.Module(body,[]),p.name,'exec'),d)

def pure():
    d=dict(re=re,Counter=Counter)
    select(d,APP/'agents/common.py','fresh number')
    select(d,APP/'core/models.py','MAX_AGE')
    select(d,APP/'agents/proof.py','count recent_sale')
    select(d,OP,'LIMITED FIELDS PRIMARY BACKUP PREFIX END DETAIL field detail note')
    return d
def readings(d):
    prefix='GeckoTerminal: '
    suffix=' (WSOL converted at observed SOL/USD)'
    sparse='2 swaps in 5m sample, 1 signers, 1 repeat swaps, 0 tracked signers'
    full='5 swaps in 5m sample, 1 signers, 4 repeat swaps, 0 tracked signers'
    overlap='301 swaps in 5m sample, 1 signers, 300 repeat swaps, 0 tracked signers, 1 earlier fills from overlapping samples'
    def backup(p,t):return p+' / Shrine: '+t+suffix
    samples={
        'success_as_failure':'HTTP 200',
        'total_timeout_with_fallback':backup('timeout',sparse),
        'wrong_current_overlap':full+', 1 earlier fills from overlapping samples',
        'spurious_zero_overlap':full+', 0 earlier fills from overlapping samples',
        'oversized_count':'99999 swaps in 5m sample, 1 signers, 99998 repeat swaps, 0 tracked signers',
        'backup_overlap':backup('HTTP 429',overlap),
        'backup_transport':backup('HTTP 429','oversized tape'),
        'backup_conflict':backup('HTTP 429','conflicting trade identity across overlapping samples'),
        'backup_oversize_unique_count':backup('HTTP 429','too many distinct swaps in sample'),
        'backup_after_success':backup(full,sparse),
        'backup_after_denied':backup('HTTP 403',sparse),
        'bad_sum':'5 swaps in 5m sample, 2 signers, 2 repeat swaps, 1 tracked signers',
        'bad_signers':'5 swaps in 5m sample, 3 signers, 2 repeat swaps, 4 tracked signers',
        'zero_swaps':'0 swaps in 5m sample, 0 signers, 0 repeat swaps, 0 tracked signers',
        'one_current':'1 swaps in 5m sample, 1 signers, 0 repeat swaps, 0 tracked signers',
        'five_current':full,'full_page_plus_one':overlap,
        'local_then_sparse':backup('local request limit',sparse),
        'cooldown_then_full':backup('HTTP 429 cooldown',full),
        'server_failure_then_none':backup('HTTP 503','no fresh swaps'),
        'primary_cooldown':'HTTP 429 cooldown','primary_429':'HTTP 429',
        'missing_issuer_transport':'unavailable','no_fresh':'no fresh swaps',
        'unknown_text':'invented diagnostic','invalid_tail':'HTTP 429x'}
    out={key:d['note']([prefix+t]) for key,t in samples.items()}
    out['repeat']=d['note']([prefix+'HTTP 429',prefix+'no fresh swaps'])
    out['missing']=d['note']([])
    return out
def times(d):
    codes=Counter()
    stamp=300
    stamps=[None,False,'290',{},0,-1,179.999999,180,180.0001,230,300,300.0001,1e21,float('nan'),float('inf')]
    sellers=[None,False,True,'0',0,0.,-1,1,2,10**9,10**9+1,{}]
    for sale,flow,n,creator in itertools.product(stamps,stamps,sellers,['issuer','']):
        e=dict(mint='asset',pair='pool',creator=creator,seller_wallets=n,sale_at=sale,flow_at=flow)
        flag=d['field'](e,stamp)
        ok=d['recent_sale'](SimpleNamespace(**e),stamp)
        assert (flag=='looks_current')==ok
        codes[flag]+=1
    e=dict(mint='asset',pair='pool',creator='issuer',seller_wallets=1,sale_at=300,flow_at=300)
    changing=[d['field'](e,t)for t in (299,300,420,420.0001)]
    assert changing==['future','looks_current','looks_current','stale']
    return dict(total=sum(codes.values()),classes=dict(codes),sequence=changing,decision_equivalence=True)
def main():
    assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
    d=pure()
    r=dict(operator=sha(OP),script=sha(Path(__file__)),timing=times(d),notes=readings(d))
    data=(json.dumps(r,indent=2,sort_keys=True)+'\n').encode()
    if sys.argv[1:]==['record']:
        with (HERE/('Probe-'+r['operator'][:12]+'.json')).open('xb') as f:f.write(data)
    print(r['operator'],r['timing'],r['notes'])
if __name__=='__main__':main()
