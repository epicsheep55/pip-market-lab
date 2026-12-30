"""Check the reference overlay against the preserved projection, independent of adapters."""
from collections import Counter,defaultdict
from pathlib import Path
from fractions import Fraction
from datetime import date, timedelta
import json
import runpy

HERE=Path(__file__).resolve().parent
e=runpy.run_path(str(HERE/'evidence.py'))
g=e['g']
get,inert,digest,obj=[e[x] for x in ('get','inert','digest','obj')]
BASE=HERE.parent/'dataset'
def previous_date(s):
    d=date.fromisoformat(s)-timedelta(days=1)
    while d.weekday()>4 or d==date(2026,11,26):d-=timedelta(days=1)
    return d.isoformat()
def check():
    d=BASE/'history'
    summary=inert(d,'source.json')
    m=obj(summary)
    body=inert(d,'rows.jsonl')
    # Two approved labels map to fixed sibling files. No path supplied by a source is followed.
    labels={'../first/rows.jsonl':'first/rows.jsonl','../first/source.json':'first/source.json'}
    for fn in ('input.receipt.json','projection.jsonl','rows.jsonl','dispositions.jsonl'):
        labels[fn]='history/'+fn
    assert set(labels)==set(m['hashes'])
    for k,rel in labels.items():
        assert m['hashes'][k]==e['hashfile'](BASE,rel)
    allowed={e['SOURCES'][s] for s in ('us','sec','settlement')}
    g['inspect_package'](summary,body,allowed,(digest(summary),digest(body)))
    index=defaultdict(list)
    for b in inert(BASE,'first/rows.jsonl').splitlines():
        r=obj(b)
        index[r['symbol']].append(r)
    projection=inert(d,'projection.jsonl')
    by_line={}
    by_symbol=defaultdict(list)
    for b in projection.splitlines():
        source=json.loads(b.decode('utf-8'),parse_constant=g['fail'],parse_float=g['fail'])
        assert len(source)==6
        n,day,serial,symbol,desc,price=source
        assert type(n)is int and n not in by_line
        by_line[n]=source
        by_symbol[symbol].append(source)
    assert len(by_line)==m['archive_receipt']['projected']
    obs=Counter()
    seen=set()
    for b in body.splitlines():
        r=obj(b)
        symbol=r['symbol']
        assert r['source']=='sec_ftd' and symbol not in seen
        seen.add(symbol)
        assert len(index[symbol])==1
        parent=index[symbol][0]
        assert parent['line']==r['directory_line']
        assert all(parent[k]==r[k] for k in ('country','venue','name','kind','issuer_id'))
        assert r['country']=='US' and r['currency']=='USD' and r['volume'] is None
        members=by_symbol[symbol]
        assert max(z[1] for z in members)==r['settlement_date'].replace('-','')
        assert len({z[2] for z in members})==len({z[4] for z in members})==1
        assert len(members)==len({z[1] for z in members})
        for prefix,field in (('','price'),('prior_','prior')):
            if r[field] is None:
                assert r[prefix+'asof'] is None
                if prefix:
                    assert r['prior_input_line'] is None and r['prior_settlement_date'] is None
                else:
                    missing=by_line[r['input_line']][-1]
                    assert missing in (None,'.') or Fraction(missing)<=Fraction(1,100)
                continue
            _,day,serial,s,desc,p=by_line[r[prefix+'input_line']]
            assert serial==r['security_ordinal'] and s==symbol and desc==r['sec_description']
            assert Fraction(p)==Fraction(r[field])>Fraction(1,100)
            local=r[prefix+'settlement_date']
            assert local.replace('-','')==day and previous_date(local)==r[prefix+'asof']
            if prefix:assert local==r['asof']
        obs['associated']+=1
        obs['marked']+=int(r['price'] is not None)
        obs['paired_reference_only']+=int(r['prior'] is not None)
        obs['official_close_rows']+=int(r['price_kind']=='close')
        obs['unknown_instrument_type']+=int(r['kind']=='unknown')
    assert obs['associated']==m['rows'] and obs['marked']==m['price_rows']
    assert obs['paired_reference_only']==m['prior_rows'] and obs['official_close_rows']==0
    return dict(summary_digest=digest(summary),rows_digest=digest(body),counts=dict(obs),
                distinct_settlement_source_records=len(by_line),calendar_inferred=True,
                adds_listings=0,official_prices_certified=False)
if __name__=='__main__':print(json.dumps(check(),sort_keys=True))
