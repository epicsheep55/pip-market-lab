"""Summarize the bound exact report for human inspection only."""
import csv
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
RAW=(HERE/'Report.json').read_bytes()
assert sha256(RAW).hexdigest()=='c3b8af23668c04fdf139b2f090d76057a13dc038b19461a12907360ca5e5f288'
R=json.loads(RAW)


def show(num):
    if num is None:
        return ''
    f=Fraction(num)
    return format(Decimal(f.numerator)/(Decimal(f.denominator)*1_000_000),'.9f')


def flatten(scope,one,metric):
    view=one[metric]
    c=one['coverage']
    row=dict(scope=scope,group=one['group'],id=one['id'],rule=one['label'],metric=metric,
             starts=c['starts'],matched=c['comparable'],unknown=c['unknown'],
             selected_all_usd=show(view['all_picks']['sum']),
             selected_unmatched_usd=show(view['unmatched_picks']['sum']),
             selected_matched_usd=show(view['matched_picks']['sum']))
    for kind in ('including','excluding'):
        pg=view[kind]
        row[kind+'_benchmark_usd']=show(pg['benchmark']['sum'])
        row[kind+'_gap_usd']=show(pg['difference']['sum'])
        row[kind+'_mean_gap_usd']=show(pg['difference']['mean'])
        row[kind+'_median_gap_usd']=show(pg['difference']['median'])
        for s in ('above','equal','below'):
            row[kind+'_'+s]=pg['difference']['signs'][s]
    return row


def main():
    rows=[flatten(scope,v,metric) for scope in ('all_starts','without_SOL_picks')
          for v in R[scope]['by_path'].values() for metric in ('gross','net')]
    assert len(rows)==76
    buf=io.StringIO(newline='')
    w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    raw=buf.getvalue().encode('ascii')
    out=HERE/'ByPath.csv'
    if not out.exists():
        with out.open('xb') as o:
            o.write(raw)
    assert out.read_bytes()==raw
    print(sha256(raw).hexdigest())


if __name__=='__main__':
    main()
