"""Read and classify one disjoint segment of watch-only decisions, retaining anonymous facts only."""
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime
from collections import Counter
import time,sys,json,hashlib,math
F=Path(__file__).resolve().parent
S=F.parent/'sample'
PINS=["fe196c85e61651edabfcd26d161bfdf08a3e59287ac00e3a16da7f3dd4ecbe6d","83678b83912e265007c3c1f578a0df2c2fe1aaacc689190435bee31bb532f1b0","71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee","c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e","b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a","17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb","74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b","0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687","2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"]
def sha(p):
    assert p.resolve()==p and p.is_file()
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(S/'first.py')==PINS[1]
sys.path.insert(0,str(S))
import first as f
sys.path.pop(0)
assert Path(f.__file__).resolve()==S/'first.py'
f.A=int(datetime.fromisoformat('2026-12-29T22:32:00+00:00').timestamp())
f.B=f.A+300
def inputs():
    return [sha(x)for x in (F/'Plan.md',S/'first.py',*(f.APP/v for v in
                 ('agents/risk.py','agents/trade.py','core/models.py','core/limits.py','agents/proof.py','core/pipeline.py','data/entry_quotes.py')))]
def write(name,item):
    dest=F/name
    assert dest.resolve()==dest and not dest.exists()
    with dest.open('xb')as t:t.write((json.dumps(item,sort_keys=True,indent=2,allow_nan=False)+'\n').encode())
    return sha(dest)
def units(value):
    assert f.m.number(value,0,1)
    result=D(str(value))*1000000
    assert int(result)==result
    return int(result)
def price(text):
    v=str(text or '').casefold()
    for part,tag in (
        ('failed safety check','safety'),('no verified recent','no_sale'),('unavailable or full','availability'),
        ('chart check','chart'),('deferred','deferred'),('impact','impact'),('timed out','timeout'),
        ('expired','expired'),('cooldown','cooldown'),('http 429','throttled'),('rate limit','throttled'),
        ('http 400','no_quote'),('http','http'),('intermediate asset','extra_asset'),('bridge','bridge'),
        ('route split','split'),('misses audited','wrong_pool'),('unsupported','unsupported'),
        ('no supported','unsupported'),('slippage','threshold'),('not verified','unverified'),
        ('malformed','malformed'),('invalid','invalid'),('inconsistent','inconsistent'),
        ('missing','missing'),('unavailable','unavailable')):
        if part in v:return tag
    if v=='verified':return 'verified'
    return 'other'
def macro(text,yes):
    if yes:return 'approved'
    v=str(text or '').casefold()
    for part,tag in (('equity circuit','equity'),('trend or 24h','macro_missing'),('24h btc','market'),
                     ('migration check','migration'),('portfolio marks','portfolio'),('order outside','size'),
                     ('entry and immediate','cost'),('unknown network','no_fee')):
        if part in v:return tag
    return 'route_'+price(v)
def infer(c,at,covered,principal,fee):
    num=f.m.number
    if not (num(c.get('macro_at'))and 0<=at-c['macro_at']<=600
        and num(c.get('btc_change_pct'),-100,1000)and num(c.get('sol_change_pct'),-100,1000)
        and num(c.get('volatility_pct'),0,1000)):return 'macro_missing'
    if c['btc_change_pct']<=-6 or c['sol_change_pct']<=-10 or c['volatility_pct']>=20:return 'market'
    if c.get('migration_verified')is not None and not covered:return 'migration'
    if not 500000<=principal<=1000000:return 'size'
    if c.get('quote_full')is not True or c.get('quote_status')!='verified':
        return 'route_'+price(c.get('quote_status')or 'missing')
    if c.get('quote_pool')!=c.get('pair')or c.get('quote_mint_in_scope')!=c.get('mint'):return 'route_other'
    a,b=c.get('quote_at'),c.get('exit_quote_at')
    if not (num(a)and num(b)and 0<=at-a<=60 and 0<=at-b<=60):return 'route_expired'
    if not 0<=b-a<=12:return 'route_other'
    if not all(type(c.get(k))is int and 0<c[k]<2**64 for k in ('entry_quote_raw','tokens_quote_raw','return_quote_raw')):return 'route_missing'
    if principal!=c['entry_quote_raw']or not num(c.get('impact_pct'),0,100):return 'route_other'
    if c.get('quote_usdc_price')is not None:return 'bound_conversion'
    if c['impact_pct']>1:return 'route_impact'
    if fee>100000:return 'no_fee'
    if (c['return_quote_raw']-2*fee)*20<19*principal:return 'cost'
    return 'approved'
def annotate(log,row):
    c=log['evidence']
    v,=[v for v in log['votes'] if v['agent']=='MACRO_CHIEF']
    principal,fee=map(units,(log['plan']['amount'],log['plan']['gas_usd']))
    assert principal and f.m.number(log.get('amount'))and units(log['amount'])==principal
    back=c['return_quote_raw']if row['quote']else None
    row.update(principal=principal,fee=fee,back=back,macro_reason=macro(v['reason'],row['macro']),
               quote_reason=price(c.get('quote_status')),inferred=infer(c,log['at'],row['covered'],principal,fee),
               threshold=(19*principal+19)//20+2*fee,
               ceiling=(20*back-19*principal)//40 if back is not None else None)
    return row
def verified(q):
    return all(q[x]for x in ('dex','source','confirmed','same_mint','same_pool','covered'))and (
        q['asset']!=q['pool']and q['migration_at']is not None and D(0)<=D(str(q['at']))-D(str(q['migration_at']))<=90)
def summarize(qs):
    def counts(k):return dict(Counter(r[k]for r in qs))
    return dict(total=len(qs),quote_reasons=counts('quote_reason'),macro_reasons=counts('macro_reason'),
                match=sum(q['macro_reason']==q['inferred']for q in qs),
                by_size=dict(Counter(str(r['principal'])for r in qs)),usable=sum(q['quote']for q in qs),
                above_neutral=sum(q['threshold']>q['principal']for q in qs),
                thresholds=sorted({(r['principal'],r['fee'],r['threshold'])for r in qs}),
                fees_if_quoted=[q['ceiling']for q in qs if q['quote']])
def observe():
    t=time.time()
    assert f.B+30<=t<f.B+600 and inputs()==PINS
    write('Attempt.json',dict(start=t,inputs=PINS,reader=sha(Path(__file__).resolve())))
    try:
        f.disarmed()
        logs=f.public_lines()
        rows,reference=f.project(logs)
        for v,r in zip(logs,rows,strict=True):annotate(v,r)
        assert len(rows)==reference['observations']
        group=[r for r in rows if verified(r)and r['migration']and r['rug']]
        report=dict(all=summarize(rows),guard=summarize(group),market=sum(verified(r)for r in rows),
                    unique_pairs=len({(r['asset'],r['pool'])for r in rows}),votes_unchanged=True,permission=False,
                    attempt=sha(F/'Attempt.json'),forward_trades=0,coverage=True,disarmed_checks=2)
        f.disarmed()
        assert inputs()==PINS
    except Exception as ex:
        issues=('incompatible_record','invalid_time','evidence','ballots','tally','invariant')
        safe=ex.args[0]if ex.args and ex.args[0]in issues else 'validation'
        write('Unavailable.json',dict(kind=type(ex).__name__,reason=safe,forward_trades=0))
        print('no evidence',type(ex).__name__,safe)
        return
    report.update(rows=write('Rows.json',rows))
    write('Counts.json',report)
    print(json.dumps(report))
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)and __debug__
    if sys.argv[1:]==['read']:observe()
    elif sys.argv[1:]==['prepare']:
        assert inputs()==PINS and f.B-f.A==300
        print('ready',f.A,f.B,sha(Path(__file__).resolve()))
    else:raise SystemExit('choose prepare or read')
