"""Source inventory for the four first-entry codes in the closed study. Static text only."""
import ast
from pathlib import Path

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[1]
TRIAL=FIXED/'operator/trial02'
FILES={
    'dispatcher':(FIXED/'routing/control/dispatcher.py',None),
    'market_checks':(TRIAL/'data/market_checks.py',{'_request'}),
    'entry_quotes':(TRIAL/'data/entry_quotes.py',{'_raw','_impact','_reject_split_detour','_route','_reference_check'}),
    'route_preview':(TRIAL/'data/route_preview.py',{'measure','placeholder'}),
    'release':(FIXED/'operator/study/release.py',{'receive'}),
}
RETAINED={'entry_response','entry_route_refused','entry_wrong_pool','entry_impact'}


def alternatives(name,line,node,module):
    if isinstance(node,ast.Constant):
        return [node.value]
    if name=='market_checks' and line==78:
        return ['HTTP 400','HTTP 503']
    if name=='entry_quotes' and line in {130,140,146,158,222,228,290}:
        return ['unsupported intermediate asset']+(['unsupported SOL bridge'] if line==290 else [])
    if (name,line) in {('entry_quotes',114),('dispatcher',69),('dispatcher',156),('route_preview',79)}:
        return [('Jupiter estimate · ' if name=='route_preview' else '')+module['route']._impact_text(1.1)]
    raise AssertionError((name,line))


def scope(name,line):
    if name=='dispatcher' and line in {31,80,85,124,137,180,193} or name=='market_checks' and line==60:
        return 'before_dispatch'
    if name=='market_checks' and line==90:
        return 'earlier_stream_limit'
    if name=='entry_quotes' and line==239:
        return 'unreachable_after_throw'
    if name=='route_preview':
        return 'build_only'
    if name=='dispatcher' and line in {44,69,156} or name=='entry_quotes' and line==114:
        return 'order_only'
    return 'either'


def check(module):
    explain=module['explain']
    assert module['checks']._LIMIT==196608
    from live import routes
    assert 'priceImpactPct' in routes._BUILD_FIELDS and 'priceImpact' not in routes._BUILD_FIELDS
    records=[]
    scanned=0
    for name,(file,select) in FILES.items():
        tree=ast.parse(file.read_bytes())
        for fn in ast.walk(tree):
            if not isinstance(fn,(ast.FunctionDef,ast.AsyncFunctionDef)) or select and fn.name not in select:
                continue
            for item in ast.walk(fn):
                if not isinstance(item,ast.Raise) or not isinstance(item.exc,ast.Call):
                    continue
                if ast.unparse(item.exc.func) not in ('Unavailable','checks.Unavailable','ImpactLimit','_BridgeMismatch'):
                    continue
                scanned+=1
                for msg in alternatives(name,item.lineno,item.exc.args[0],module):
                    code=explain('entry '+msg,[])
                    if code in RETAINED:
                        records.append(dict(code=code,source=name,line=item.lineno,scope=scope(name,item.lineno)))
    assert len({(r['source'],r['line']) for r in records})==len(records)
    assert {r['code'] for r in records}==RETAINED
    # Generic dispatcher catches, deadline failures and split diagnostics retain different labels.
    other=['quote timed out','malformed quote','quote unavailable','unsupported route split',
           'no public Jupiter quote (HTTP 400)','inconsistent price impact','invalid price impact',
           'missing price impact','unsupported SOL bridge','expired round trip','unexpected transaction or account']
    assert all(explain('entry '+s,[]) not in RETAINED for s in other)
    assert explain('entry unsupported route split',['entry_candidate_bad_bps'])=='entry_candidate_bad_bps'
    return dict(unavailable_sites=scanned,
                retained_candidates=sorted(records,key=lambda x:(x['code'],x['source'],x['line'])),
                separate_controls=len(other)+1)
