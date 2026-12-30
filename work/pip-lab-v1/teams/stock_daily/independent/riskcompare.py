"""Compare separately generated drawdown summaries. Includes a negative control."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify import *
from challenge import SCOPE


def flatten(rows):
    result = {}
    for row in rows:
        key = row['cost']+'/'+row['strategy']
        need(key not in result,'duplicate risk path')
        result[key] = row
    return result


def validate(reference, observed):
    diff = []
    counts = 0
    observed = flatten(observed)
    need(observed.keys() == reference.keys(), 'missing or added case')
    for k, r in reference.items():
        for mine, other in [('with_entries','with_entry'),('daily','close_only')]:
            p, q = r[mine], observed[k][other]
            need(type(q['marks']) is int and q['marks'] == p['points'], 'session count')
            counts += 1
            for i,j in [('dollars','max_usd'),('percent','max_pct')]:
                delta = abs(D(p[i]['decline'])-D(q[j]))
                need(delta <= D('1e-12'), f'different drawdown {k} {mine} {i} {delta}')
                diff.append(delta)
    return {'paths':len(reference),'marks_compared':counts,'drawdowns_compared':len(diff),
            'exact':sum(d==0 for d in diff), 'max_error':str(max(diff,default=D(0))),
            'disagreements':0}


def challenge():
    path = dict(points=3,dollars=dict(decline='8.750000000000'),percent=dict(decline='1.5'))
    original = {'stress/cash':{'with_entries':path,'daily':path}}
    view = dict(marks=3,max_usd='8.75',max_pct='1.500000000000')
    row = dict(strategy='cash', cost='stress',with_entry=view,close_only=view)
    need(validate(original,[row])['exact']==4, 'fixture')
    failures = 0
    for altered in [[], [row,row], [dict(row,with_entry=dict(view,marks=2))],
                    [dict(row,close_only=dict(view,max_usd='8.749999999998'))],
                    [dict(row,with_entry=dict(view,max_pct='-1.500000000000'))]]:
        try:
            validate(original,altered)
        except ValueError:
            failures += 1
    need(failures==5, 'negative controls')
    return failures


def main():
    audit(SCOPE)
    n = challenge()
    if len(sys.argv) == 1:
        print(n,'rejections')
        return
    root, pin, primary, expected, out = sys.argv[1:]
    source = open_doc(str(basename(root)),pin)
    trial = open_doc(primary,expected)
    result = validate(source['outcomes'],trial['paths'])
    report = dict(reference=pin,trial=expected,checks=result,negative_controls=n,
                  script=digest(Path(__file__).read_bytes()))
    print('risk match',save(basename(out), encode(report)),result)


if __name__ == '__main__':
    main()
