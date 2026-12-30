"""Separates impact and leg information locally. No new quote, approval, wallet, or authority."""
from pathlib import Path
from datetime import datetime
from decimal import Decimal as D
import re,sys,time,hashlib,json
from collections import Counter
F=Path(__file__).resolve().parent
W=F.parent/'diagnosis'
PLAN,READER=["c0613ef7dbe9455097eb8b8f4cafabf8967ba77dba9fcd289858ddc1e281ea8d","4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae"]
def sha(p):
    assert p==p.resolve()and p.is_file()
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(F/'Plan.md')==PLAN and sha(W/'observe.py')==READER
sys.path.insert(0,str(W))
import observe as d
sys.path.pop(0)
assert Path(d.__file__).resolve()==W/'observe.py'
f=d.f
A=int(datetime.fromisoformat('2026-12-29T22:42:00+00:00').timestamp())
B=A+600
def impact(text):
    v=str(text or '').strip().casefold()
    side=('buy' if v.startswith('entry ')or 'on entry'in v else 'sale'if v.startswith('exit ')or 'on exit'in v else 'unknown')
    skipped='exit quote skipped'in v
    other=any(s in v for s in ('intermediate asset','route','bridge','audited pool','detour','market mismatch'))
    band='unknown'
    if 'impact' not in v:kind='none'
    elif 'invalid price impact'in v:kind='invalid'
    elif 'missing price impact'in v:kind='missing'
    elif m:=re.search(r'\bimpact\s+(\d{1,5}(?:\.\d{1,42})?(?:e[-+]?\d{1,3})?)%\s+exceeds the 1% cap',v):
        n=D(m[1])
        kind='above' if n>1 else 'boundary'
        band='le1' if n<=1 else '1to2' if n<=2 else '2to5' if n<=5 else '5to10' if n<=10 else 'gt10'
    else:kind='unclear'
    return dict(side=side,impact_kind=kind,band=band,route_also=other,exit_skipped=skipped)
def summary(group):
    def count(k):return dict(Counter(r[k]for r in group))
    previous={};changes=0;new_usable=0;new_macro=0
    for r in group:
        key=(r['asset'],r['pool'],r['principal'])
        if key not in previous:previous[key]=r;continue
        before=previous[key]
        changes+=any(before[k]!=r[k]for k in ('side','impact_kind','quote_reason','band','route_also','exit_skipped','quote','macro','rug'))
        new_usable+=bool(r['quote']and not before['quote'])
        new_macro+=bool(r['macro']and not before['macro'])
    return dict(reviews=len(group),pools=len({(q['asset'],q['pool'])for q in group}),pool_sizes=len(previous),
                repeats=len(group)-len(previous),changed=changes,later_usable=new_usable,later_macro=new_macro,
                quote=count('quote_reason'),reason=count('macro_reason'),impact=count('impact_kind'),
                bands=count('band'),sides=count('side'),base=count('base'),exit_skipped=sum(r['exit_skipped']for r in group),
                compound=sum(q['route_also']and q['impact_kind']!='none'for q in group),
                usable=sum(q['quote']for q in group),size=dict(Counter(str(q['principal'])for q in group)))
def observe():
    t=time.time()
    assert B+30<=t<B+600 and d.inputs()==d.PINS
    f.A,f.B=A,B
    d.F=F
    d.write('Attempt.json',dict(start=t,plan=PLAN,reader=READER,program=sha(Path(__file__).resolve())))
    try:
        f.disarmed()
        logs=f.public_lines()
        rows,report=f.project(logs)
        for v,r in zip(logs,rows,strict=True):
            d.annotate(v,r)
            c=v['evidence']
            r.update(impact(c.get('quote_status')))
            r['base']={f.m.NATIVE:'SOL',f.m.STABLE:'USDC'}.get(c.get('quote_mint'),'other')
        assert report['observations']==len(rows)
        guarded=[q for q in rows if d.verified(q) and q['migration']and q['rug']]
        result=dict(all=summary(rows),guard=summary(guarded),guard50=summary([r for r in guarded if r['principal']==500000]),
                    public_only=True,disarmed_checks=2,permission=False,forward_trades=0,attempt=sha(F/'Attempt.json'))
        f.disarmed()
        d.F=W
        assert d.inputs()==d.PINS and sha(F/'Plan.md')==PLAN and sha(W/'observe.py')==READER
        d.F=F
        assert d.PINS==["fe196c85e61651edabfcd26d161bfdf08a3e59287ac00e3a16da7f3dd4ecbe6d","83678b83912e265007c3c1f578a0df2c2fe1aaacc689190435bee31bb532f1b0","71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee","c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e","b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a","17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb","74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b","0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687","2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"]
    except Exception as ex:
        d.F=F
        reason=ex.args[0]if ex.args and ex.args[0]in ('incompatible_record','invalid_time','evidence','ballots','tally','invariant')else 'validation'
        d.write('Unavailable.json',dict(missing=True,kind=type(ex).__name__,reason=reason,forward_trades=0))
        print('missing',type(ex).__name__,reason)
        return
    result.update(rows=d.write('Rows.json',rows))
    d.write('Counts.json',result)
    print(json.dumps(result))
def test():
    assert d.inputs()==d.PINS
    assert impact('Impact 1.42% exceeds the 1% cap on entry · exit quote skipped')==dict(side='buy',impact_kind='above',band='1to2',exit_skipped=True,route_also=False)
    assert impact('exit invalid price impact')['side']=='sale'
    for price,band in (('1','le1'),('1.0000000000001','1to2'),('2.01','2to5'),('5','2to5'),('5.0000001','5to10'),('10','5to10'),('10.1','gt10')):
        r=impact('exit unsupported SOL bridge · Impact '+price+'% exceeds the 1% cap')
        assert r['route_also']and r['side']=='sale'and r['band']==band and r['impact_kind']==('boundary'if band=='le1'else'above')
    for input_text,kind in [(None,'none'),('unavailable','none'),('entry missing price impact','missing'),
                    ('invalid price impact','invalid'),('unknown impact','unclear'),('Impact 0.98% exceeds the 1% cap','boundary')]:
        assert impact(input_text)['impact_kind']==kind
    print('15 categories and boundaries checked',A,B,sha(Path(__file__).resolve()))
if __name__=='__main__':
    assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)
    if sys.argv[1:]==['test']:test()
    elif sys.argv[1:]==['read']:observe()
    else:raise SystemExit('choose read or test')
