"""Twelve-screen information bounds. A null receipt represents an unpublished slot."""
from pathlib import Path
from hashlib import sha256
import json
import runpy

HERE=Path(__file__).resolve().parent
LIVE=HERE.parents[1]
FIRST=(LIVE/'operator'/'First.json').read_bytes()
assert sha256(FIRST).hexdigest()=='ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517'
FIRST=json.loads(FIRST)
START=17738
SLOTS=12
COUNTS=('candidates','requested','complete')
OTHER=('skipped','failed')
MATCHED=('pair_50','pair_82','fresh_rows','cost_veto')
PROOF=runpy.run_path(str(HERE/'residual'/'overlap.py'))


def value(n):
    if type(n) is not int or n<0:
        raise ValueError('nonnegative integer count required')
    return n


def row(slot,record):
    cycle=START+slot
    if record is None:
        return dict(cycle=cycle,coverage='missing',upper=None)
    if type(record) is not dict or value(record.get('cycle'))!=cycle:
        raise ValueError('wrong cycle or duplicate')
    c=record.get('counts')
    if type(c) is not dict:
        raise ValueError('absent counts')
    summary={k:value(c.get(k)) for k in COUNTS}
    summary.update({k:value(record.get(k)) for k in OTHER})
    n,q,p=(summary[k] for k in COUNTS)
    if not p<=q<=n<=3 or q+summary['skipped']>n or p+summary['failed']>q:
        raise ValueError('inconsistent counts')
    if not slot:
        for key in COUNTS+OTHER:
            original=FIRST['counts'][key] if key in COUNTS else FIRST[key]
            if summary[key]!=original:
                raise ValueError('first cycle mismatch')
    fields=record.get('row_counts')
    if fields is None:
        return dict(cycle=cycle,coverage='counts_only',**summary,
                    **dict.fromkeys(MATCHED),upper=0 if p==0 else None)
    ceiling=PROOF['upper'](record)
    summary.update({k:value(fields.get(k,0)) for k in MATCHED})
    assert ceiling==min(p,summary['cost_veto'],summary['pair_50'],summary['fresh_rows'])
    return dict(cycle=cycle,coverage='detail',**summary,upper=ceiling)


def evaluate(records):
    if type(records) is not list or len(records)!=SLOTS:
        raise ValueError('expected twelve ordered slots')
    rows=[row(i,v) for i,v in enumerate(records)]
    measured=[r for r in rows if r['coverage']!='missing']
    detail=[r for r in rows if r['coverage']=='detail']
    def total(subset,keys):
        return {k:sum(r[k] for r in subset) if subset else None for k in keys}
    known=[r['upper'] for r in rows if r['upper'] is not None]
    return dict(rows=rows,receipts=len(measured),details=len(detail),
                screen_counts=total(measured,COUNTS+OTHER),
                reported_detail_counts=total(detail,MATCHED),
                bounded_cycles=len(known),known_upper=sum(known) if known else None,
                entire_packet_upper=sum(known) if len(known)==SLOTS else None,
                confirmed_by_counts=0,disagreements_observed=None)


def check_cases():
    def fake(cycle,size,hits):
        record=PROOF['project']([(size,True,hits)])
        record.update(cycle=cycle,skipped=0,failed=0)
        record['counts']['requested']=1
        return record
    records=[FIRST,fake(17739,50,0),fake(17740,82,1)]+[None]*9
    parsed=evaluate(records)
    assert parsed['known_upper']==0 and parsed['entire_packet_upper'] is None
    assert parsed['details']==2 and parsed['bounded_cycles']==3
    records[2]=fake(17740,50,2)
    assert evaluate(records)['known_upper']==1
    records[2].pop('row_counts')
    assert evaluate(records)['bounded_cycles']==2
    assert evaluate([None]*12)['known_upper'] is None
    records=[FIRST]+[fake(START+i,50,2) for i in range(1,SLOTS)]
    assert evaluate(records)['entire_packet_upper']==11
    assert evaluate(records)['reported_detail_counts']['cost_veto']==22
    bad=[records[1:],records+[None],[FIRST]+records[:-1],
         [dict(FIRST,skipped=1)]+records[1:],
         [FIRST,dict(records[1],failed=True)]+records[2:]]
    for example in bad:
        try:
            evaluate(example)
        except ValueError:
            continue
        raise AssertionError('bad screen set accepted')
    return dict(malformed_sets=len(bad),checked_first=row(0,FIRST),unobserved=None)
