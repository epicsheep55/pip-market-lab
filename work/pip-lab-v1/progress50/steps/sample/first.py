"""One local watch-only read. Outputs have no names, addresses, vote text or private account data."""
import hashlib,json,sys,time,os,math
from datetime import datetime, UTC
from pathlib import Path
F=Path(__file__).resolve().parent
LAB=F.parents[2]
APP=LAB.parents[1]/'outputs/crypto_consensus'
STATE=APP/'runtime/mainnet'
MATCH=LAB/'watch_lots/match.py'
A=1798582920
B=1798583340
assert datetime.fromtimestamp(A,UTC).isoformat()=='2026-12-29T22:22:00+00:00' and B==A+420
def sha(p):
    assert p.is_file()and p.resolve()==p
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(MATCH)=='128ef0d823a3e428bf096da68112a20183bbcb884019a334b1276d49f15fec94'
sys.path.insert(0,str(MATCH.parent))
import match as m
sys.path.pop(0)
assert Path(m.__file__).resolve()==MATCH
def static():
    return [sha(p)for p in [MATCH,APP/'agents/proof.py',APP/'agents/market.py',APP/'core/pipeline.py']]
def disarmed():
    d=STATE/'DISARM'
    assert STATE.resolve()==STATE and d.resolve()==d and d.is_file()and not (STATE/'STOP').exists()
def unique(pairs):
    result=dict(pairs)
    assert len(result)==len(pairs)
    return result
def output(name,obj):
    dest=F/name
    assert dest.resolve()==dest and not dest.exists()
    with dest.open('xb')as stream:stream.write((json.dumps(obj,allow_nan=False,sort_keys=True,indent=2)+'\n').encode())
    return sha(dest)
def public_lines():
    p=STATE/'decisions.jsonl'
    assert p.resolve()==p and p.is_file()
    before=p.stat()
    assert 0<before.st_size<9*1024**2
    with p.open('rb',buffering=0)as s:
        assert os.path.samestat(before,os.fstat(s.fileno()))
        b=s.read(before.st_size)
    assert len(b)==before.st_size and b.endswith(b'\n') and os.path.samestat(before,p.stat())
    data=[]
    predecessor=False
    for line in b.splitlines():
        row=json.loads(line,object_pairs_hook=unique)
        assert m.number(row['at'],1)
        if row['at']<A:predecessor=True
        elif row['at']<B:data.append(row)
    assert predecessor and os.path.samestat(before,p.stat())and p.stat().st_size>=before.st_size
    return data
def project(records):
    rows=[];names={};keys=set();chosen=[];ready=[];fifty=[]
    for i,v in enumerate(records):
        (coin,pool),path,quality,r=m.parse(v,A)
        assert (coin,v['cycle'])not in keys and pool!=coin
        keys.add((coin,v['cycle']))
        c=v['evidence'];yes={q['agent']for q in v['votes']if q['vote']=='YES'}
        assert c.get('migration_at')is None or m.number(c['migration_at'])
        t=c.get('migration_at')
        facts=dict(i=i,at=v['at'],cycle=v['cycle'],migration_at=t,
                   asset=names.setdefault(coin,len(names)+1),pool=names.setdefault(pool,len(names)+1),
                   dex=c.get('dex_id')=='pumpswap',confirmed=c.get('migration_verified')is True,
                   source=c.get('migration_source')=='Solana finalized · PumpSwap',
                   same_mint=c.get('migration_mint')==coin,same_pool=c.get('migration_pool')==pool,
                   covered=v.get('migration_coverage') is True,
                   migration='MIGRATION'in yes,rug='RUG_GUARD'in yes,macro='MACRO_CHIEF'in yes,
                   veto=bool(v['vetoes']),quote=quality=='usable',amount=r['amount'])
        if all(facts[k]for k in ('dex','confirmed','source','same_mint','same_pool','covered'))and m.fresh(t,m.frac(v['at']),90):
            ready.append(i)
        if r['guard']and 'MACRO_CHIEF'in yes and not v['vetoes']:
            assert i in ready
            chosen.append(i)
            if r['amount']==500000 and quality=='usable':fifty.append(i)
        rows.append(facts)
    times=sorted(set(r['at']for r in rows))
    assert times and times[0]-A<=90 and B-times[-1]<=90 and all(y-x<=120 for x,y in zip(times,times[1:]))
    return rows,dict(observations=len(rows),eligible_at_review=len(ready),qualifying=chosen,exact50=fifty,
                     selected=chosen[0]if chosen else None,selected_exact50=bool(chosen and chosen[0]in fifty),
                     rejected=len(rows)-len(chosen),fresh_trades=0,route_verified=False,costs_verified=False)
def observe():
    start=time.time();assert B+30<=start<B+600
    assert not any((F/x).exists()for x in ['Attempt.json','Rows.json','Findings.json'])
    pins=static()
    assert pins==["128ef0d823a3e428bf096da68112a20183bbcb884019a334b1276d49f15fec94","74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b","96f07dc35d0ac97749c7a732a4010063c40a6f955b38be7c7cbc7ff9d33c87a3","0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687"]
    plan=sha(F/'Plan.md')
    assert plan=='6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135'
    output('Attempt.json',dict(plan=plan,program=sha(Path(__file__).resolve()),inputs=pins,time=start))
    try:
        disarmed()
        records=public_lines()
        rows,report=project(records)
        disarmed()
        assert pins==static()
    except Exception as ex:
        codes=('incompatible_record','invalid_time','evidence','ballots','tally','invariant')
        code=ex.args[0]if ex.args and ex.args[0]in codes else 'read_or_coverage'
        output('Unavailable.json',{'missing':True,'reason':type(ex).__name__,'stage':code,'trades':0})
        print('Missing coverage',type(ex).__name__)
        return
    report.update(rows=output('Rows.json',rows),attempt=sha(F/'Attempt.json'),disarmed_before=True,disarmed_after=True,
                  no_rotation_during_read=True,raw_validated=len(records),unreadable=0,reference_only=True)
    output('Findings.json',report)
    print(report)
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    if sys.argv[1:]==['read']:observe()
    elif sys.argv[1:]==['prepare']:print('plan',sha(F/'Plan.md'),'sources',len(static()))
    else:raise SystemExit('prepare or read')
