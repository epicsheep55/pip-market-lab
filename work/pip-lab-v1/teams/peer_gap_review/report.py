"""Independent equal-choice comparison at each recorded decision."""
from collections import Counter
from fractions import Fraction as Q
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import reconstruct as r


def exact(x):
    """Exact rational number of microdollars, encoded as a simple fraction string."""
    return str(Q(x)) if x is not None else None


def signs(seq):
    return dict(above=sum(x>0 for x in seq),equal=sum(x==0 for x in seq),below=sum(x<0 for x in seq))


def stats(points):
    points=[Q(p) for p in points]
    return dict(sum=exact(sum(points)) if points else None,median=exact(median(points)) if points else None,
                mean=exact(sum(points)/len(points)) if points else None,signs=signs(points))


def pick(row):
    actual,=(p for p in row['alternatives'] if p['symbol']==row['selected'])
    r.ensure(actual['net'] is not None and actual['gross'] is not None,'absent actual')
    return actual


def calculate(row):
    choices=row['alternatives']
    actual=pick(row)
    r.ensure(len(choices)>=2 and len(choices)==len({c['symbol'] for c in choices}),'universe')
    r.ensure(all((p['gross'] is None)==(p['net'] is None) for p in choices),'price status')
    known=all(p['gross'] is not None for p in choices)
    r.ensure(row['comparable']==known,'row coverage')
    ret={'known':known,'actual':{k:actual[k] for k in r.MONEY}}
    if known:
        for kind in r.MEANS:
            subset=[p for p in choices if kind=='including' or p['symbol']!=row['selected']]
            ret[kind]={k:Q(sum(v[k] for v in subset),len(subset)) for k in r.MONEY}
        for k in r.MONEY:
            # A self-included comparison attenuates the leave-one-out gap by (n-1)/n.
            a=actual[k]
            r.ensure((a-ret['including'][k])*len(choices)==(a-ret['excluding'][k])*(len(choices)-1),
                     'mean identity')
    return ret


def coverage(rows):
    slots=sum(len(row['alternatives']) for row in rows)
    bad=[p for row in rows for p in row['alternatives'] if p['net'] is None]
    known=sum(row['comparable'] for row in rows)
    collide=[row for row in rows if row['next_actual'] is not None and
             any(p['net'] is not None and p['at']>=row['next_actual'] for p in row['alternatives'])]
    return dict(starts=len(rows),comparable=known,unknown=len(rows)-known,
                unique_decision_seconds=len({q['decision'] for q in rows}),
                unique_basket_decisions=len({(q['group'],q['decision']) for q in rows}),
                unique_basket_decision_picks=len({(q['group'],q['decision'],q['selected']) for q in rows}),
                universe_counts=dict(Counter(str(len(q['alternatives'])) for q in rows)),
                tickets=dict(Counter(str(q['ticket']) for q in rows)),
                choices_with_pick=slots,priced_choices=slots-len(bad),missing_choices=len(bad),
                missing_causes=dict(Counter(p['reason'] for p in bad)),
                missing_symbols=dict(Counter(p['symbol'] for p in bad)),
                peer_still_held_at_next_actual_decision=len(collide),
                including_comparable_collisions=sum(row['comparable'] for row in collide))


def summary(rows):
    sums=[calculate(q) for q in rows]
    use=[q for q in sums if q['known']]
    out=dict(coverage=coverage(rows))
    for k in r.MONEY:
        prices=[q['actual'][k] for q in use]
        out[k]=dict(all_picks=stats([q['actual'][k] for q in sums]),
                    unmatched_picks=stats([q['actual'][k] for q in sums if not q['known']]),
                    matched_picks=stats(prices))
        for kind in r.MEANS:
            avg=[q[kind][k] for q in use]
            gaps=[a-b for a,b in zip(prices,avg,strict=True)]
            out[k][kind]=dict(benchmark=stats(avg),difference=stats(gaps))
    return out


def across_accounts(rows):
    out={}
    for k in r.MONEY:
        out[k]={}
        for which in r.MEANS:
            eligible=[p for p in rows if p['coverage']['comparable']]
            raw=[Q(p[k]['matched_picks']['sum']) for p in eligible]
            base=[Q(p[k][which]['benchmark']['sum']) for p in eligible]
            gaps=[Q(p[k][which]['difference']['sum']) for p in eligible]
            out[k][which]=dict(accounts=len(gaps),unavailable=len(rows)-len(gaps),
                               selected=stats(raw),benchmark=stats(base),difference=stats(gaps))
            r.ensure(len(raw)==len(gaps)==len(base) and sum(raw)-sum(base)==sum(gaps),'account gaps')
    return out


def slice_rows(records,books,restriction):
    rows=[q for q in records if not restriction or q['selected'] not in ('SOLUSDT','SOLUSDC')]
    by_path={}
    for group,arm in sorted(books):
        label,_=books[group,arm]
        pts=[p for p in rows if p['group']==group and p['id']==arm]
        by_path[f'{group}|{arm:02}']=dict(group=group,id=arm,label=label,**summary(pts))
    subsets={}
    for group in ('majors','solana','all'):
        pts=[p for p in rows if group=='all' or p['group']==group]
        account_rows=[rp for rp in by_path.values() if group=='all' or rp['group']==group]
        d=summary(pts)
        d['account_signs']=across_accounts(account_rows)
        for k in r.MONEY:
            for which in r.MEANS:
                for which_field in ('benchmark','difference'):
                    r.ensure(d[k][which][which_field]['sum']==d['account_signs'][k][which][which_field]['sum'],
                             'additive cross-check')
        subsets[group]=d
    return dict(by_path=by_path,subsets=subsets)


def method():
    names=('Plan.md','reconstruct.py','report.py','boundary.py','audit.py')
    return dict(study='PIP-132',inputs=r.bindings(),sources={k:r.pin((r.HERE/k).read_bytes()) for k in names})


def confirm(seal):
    obj=r.json.loads(r.source('teams/peer_gap_review/Seal.json',seal))
    r.ensure(obj['method']==method(),'revision changed')
    return obj['method']['inputs']


def score(seal):
    r.runtime()
    files=confirm(seal)
    done,unknown=r.load_books(files)
    records=[]
    masks={}
    for basket in r.NAMES:
        x=r.Market(basket,files)
        masks[basket]=dict(eligible_histogram={str(k):v for k,v in x.width.items()},
                           decisions=len(x.flags),checked_individual_masks=x.checked_masks)
        for group,arm in sorted(done):
            if group==basket:
                records+=r.replay(x,arm,done[group,arm][1])
        del x
    r.ensure(len(records)==1255,'observed population')
    report=dict(study='PIP-132',seal=seal,mask_verification=masks,excluded_unresolved=unknown,
                money='Exact rational strings, microdollars. Difference is selected minus comparison.',
                all_starts=slice_rows(records,done,False),without_SOL_picks=slice_rows(records,done,True))
    confirm(seal)
    report['records_sha256']=r.save('Records.json',records)
    print('Rows',report['records_sha256'])
    print('Report',r.save('Report.json',report))


if __name__=='__main__':
    r.ensure(len(sys.argv)==2,'supply seal SHA256')
    score(sys.argv[1])
