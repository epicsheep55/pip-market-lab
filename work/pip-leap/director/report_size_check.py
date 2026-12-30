"""Offline validation of only the decoder added in the supplied staged source.

This script reads the named public text and aggregate reports. It does not
import the feeds module, start a client, or inspect a report from a user.
"""
import ast
import gc
import hashlib
import json
import math
from pathlib import Path
import tracemalloc

HERE=Path(__file__).resolve().parent
WORK=HERE.parents[1]
SOURCES={
 'base':(WORK/'pip-marks/data/feeds.py','4ace39bffef0a2b01b94e6648cb7c6b198073fcad8f16adc24bad242e5ed161a'),
 'staged':(WORK/'pip-report-size/data/feeds.py','b17b2085553f87871ffdb3b94b4e02c113f6e4ef322b32fde83290757d82329c'),
 'tests':(WORK/'pip-report-size/tests/test_large_report.py','12d28256cb83111903405c47253cafb98bde7f848816bc3286e219112984c947')}
for key,digest in [('pre-repair','002c933e816d79ff27a7246b50753d0c1f18d02066b6e9f2201a2f537188e14c'),
                   ('oversize-check','587163d18db6138da3cec311db58dc461d6dae8598dfb2bae4c12c2769125b6f'),
                   ('size-review','022b4221375552ea3bcdc0fd1cc9c9952c92e89307b1543a977db55777352381'),
                   ('Report-suite','edf8b1dd698f5670d2a1212e801e2bc0a6a76d60f6568c85a666d5d55f20715e')]:
    SOURCES[key]=(HERE.parent/'architecture'/'normal'/(key+'.json'),digest)

def raw(key):
    path,expected=SOURCES[key]
    b=path.read_bytes()
    if hashlib.sha256(b).hexdigest()!=expected:raise ValueError('changed input '+key)
    return b

def isolated(txt):
    tree=ast.parse(txt)
    names={'_large_report','_nonfinite','_only_keys','_finite_float'}
    defs=[f for f in tree.body if isinstance(f,ast.FunctionDef)and f.name in names]
    assert len(defs)==4 and all(not f.decorator_list for f in defs)
    caps={n.targets[0].id:n.value.value for n in tree.body if isinstance(n,ast.Assign)
        and isinstance(n.targets[0],ast.Name)and n.targets[0].id in ('_DEFAULT_RESPONSE_BYTES','_FULL_REPORT_BYTES')}
    assert caps=={'_DEFAULT_RESPONSE_BYTES':2000000,'_FULL_REPORT_BYTES':4000000}
    allowed=dict(len=len,dict=dict,type=type,float=float,bytearray=bytearray,str=str,ValueError=ValueError)
    context={'__builtins__':allowed,'math':math,'json':json,**caps}
    exec(compile(ast.Module(body=defs,type_ignores=[]),'<four pure definitions>','exec'),context)
    return context['_large_report']

def verify():
    base=raw('base').decode()
    staged=raw('staged').decode()
    spec=raw('tests').decode()
    assert 'if len(buf) > 2_000_000:' in base
    assert 'if len(buf) + len(chunk) > cap:' in staged
    assert 'if len(buf) > _DEFAULT_RESPONSE_BYTES:' in staged
    assert 'value = json.loads(buf)' in staged
    assert 'if at is not None and _map(data).get("mint") == c.mint:' in staged
    dec=isolated(staged)
    def decode(doc,n):
        payload=bytearray(doc.ljust(n))
        try:
            z=dec(payload,'TEST') if n>2000000 else json.loads(payload)
        except (ValueError,TypeError,OverflowError,RecursionError)as e:
            return type(e).__name__
        return 'identity-mismatch' if not isinstance(z,dict)or z.get('mint')!='TEST' else 'decoded'
    cases={
      'same_root_key':b'{"mint":"TEST","value":0,"value":1}',
      'same_nested_key':b'{"mint":"TEST","inner":{"k":0,"k":1}}',
      'escaped_duplicate':b'{"mint":"TEST","k":0,"\\u006b":1}',
      'nonfinite_constant':b'{"mint":"TEST","value":NaN}',
      'overflow_float':b'{"mint":"TEST","value":1e9999}',
      'wrong_identifier':b'{"mint":"OTHER"}',
      'missing_identifier':b'{"data":[]}',
      'truncated':b'{"mint":"TEST"',
      'empty_audit':b'{"mint":"TEST"}'}
    status={name:[decode(doc,n)for n in (2000000,2000001)]for name,doc in cases.items()}
    assert list(status.values())[:5]==[['decoded','ValueError']]*5
    assert status['empty_audit']==['decoded','decoded']
    assert status['truncated']==['JSONDecodeError']*2
    assert status['wrong_identifier']==status['missing_identifier']==['identity-mismatch','ValueError']
    assert decode(cases['empty_audit'],4000000)=='decoded'
    assert decode(cases['empty_audit'],4000001)=='ValueError'
    assert decode(b'{"mint":"TEST","tail":"'+b','*220001+b'"}',2000001)=='ValueError'
    count=1443
    row=b'{"pool":1,"detail":{"fraction":0.5,"text":"'+b'a'*1850+b'"}}'
    fake=bytearray((b'{"mint":"TEST","markets":['+b','.join([row]*count)+b']}').ljust(2932270))
    assert len(fake)==2932270
    gc.collect()
    tracemalloc.start()
    try:
        z=dec(fake,'TEST')
        live,peak=tracemalloc.get_traced_memory()
    finally:tracemalloc.stop()
    assert len(z['markets'])==count
    examples={'input_bytes':len(fake),'synthetic_pools':count,'incremental_peak_bytes':peak,
              'live_after_decode':live,'peak_plus_input_lower_bound':peak+len(fake)}
    del z,fake
    pre=json.loads(raw('pre-repair'))[1]
    seen=json.loads(raw('oversize-check'))
    review=json.loads(raw('size-review'))
    suite=json.loads(raw('Report-suite'))
    assert pre['too_large']==134==pre['missing'] and pre['usable']==1556
    assert pre['distinct_large']==pre['distinct_large_pools']==1
    assert pre['through_exclusive_utc']-pre['from_utc']==21600
    assert pre['through_exclusive_utc']<seen['start']<review['start']
    assert pre['risk_gate_yes']==pre['rug_yes']==0
    assert seen['size']==2932270 and seen['quantity']==review['listed_pools']==1443
    assert review['quote_pool_matches']==1 and review['prior_failures']==135
    return {'inputs':{k:v for k,(p,v)in SOURCES.items()},'scope':'Hash-pinned source and aggregates. Synthetic decoder only. No network, session or app access.',
        'published_suite':suite,'published_test_methods':spec.count('async def test_'),
        'small_and_large_decode':status,'size_cutoffs':[2000000,2000001],'synthetic_memory':examples,
        'support':{'checks':1556,'oversize':134,'distinct_observed_pools':1,'later_prior_failures':135,
           'raw_bytes_in_later_sample':seen['size'],'later_canonical_bytes':review['canonical_bytes']}}
if __name__=='__main__':
    t=verify()
    body=(json.dumps(t,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/'Report-size-check.json'
    if path.exists():
        old=json.loads(path.read_bytes())
        for key,value in t.items():
            if key!='synthetic_memory':assert old[key]==value
    else:
        with path.open('xb')as f:f.write(body)
    print(hashlib.sha256(path.read_bytes()).hexdigest(), t['synthetic_memory'],t['published_test_methods'])
