"""Post-hoc checks for support and simultaneous competition. Results are descriptive."""
from itertools import groupby
from hashlib import sha256
import json
import sys
import study as s

OUT = s.HERE/'diagnostic.json'


def competition(rows):
    out = {}
    for h in ('A','B'):
        data = [r for r in rows if r['half']==h]
        cycles = [list(v) for _,v in groupby(data,key=lambda r:r['cycle'])]
        tagged = [c for c in cycles if any(t['route']=='yes' for t in c)]
        varying = lambda c: len({tuple(r[k] for k in s.BANDS) for r in c})>1
        has_choice = [c for c in cycles if varying(c)]
        support = [c for c in tagged if varying(c)]
        out[h] = dict(scans=len(cycles), multiple_candidates=sum(len(c)>1 for c in cycles),
                      different_features=len(has_choice), any_tag=len(tagged),
                      tag_and_alternative_features=len(support),
                      tag_singleton=sum(len(c)==1 for c in tagged),
                      tag_only_identical_alternative=sum(len(c)>1 and not varying(c) for c in tagged),
                      tags_less_than_17min_before_end=sum(r['route']=='yes' and
                           s.END-r['t'] < 1020 for r in data))
    return out


def build():
    src = s.sources()
    obs, tail = s.samples(src[s.PRICE])
    original = s.run()
    s.check(original==json.loads(s.OUT.read_bytes()), 'base result mismatch')
    tags = [r for r in obs if r['route']=='yes']
    support = competition(obs)
    costs = {}
    joint = json.loads(src[s.JOINT])['cohorts']
    for g in ('aligned','comparison'):
        target_reasons = {k:joint[g]['by_reason'][k]['reference']['aligned']
                          for k in ('cost','full_impact')}
        target = original['separate_cost_study']['b'][g]['spaced']['complete_size_tags']
        s.check(sum(target_reasons.values())==target['aligned'], 'planned amount split')
        costs[g] = target_reasons
    rates = {}
    for period in ('a','b','spaced_b'):
        values = original['separate_cost_study'][period[-1]]
        a,b = (values[g]['spaced'] if period=='spaced_b' else values[g]
               for g in ('aligned','comparison'))
        rates[period] = {k:round(100*(a[k]/a['n']-b[k]/b['n']),4)
                         for k in ('complete','after_impact','after_cost')}
        for d in (a,b):
            s.check(d['complete']==d['reasons']['full_impact']+d['reasons']['cost'] and
                    d['after_impact']==d['complete']-d['reasons']['full_impact'] and
                    d['after_cost']==d['after_impact']-d['reasons']['cost'], 'net of reasons')
    return dict(design='Post-hoc support only. No retuning or new outcome.',
                receipt=sha256(s.OUT.read_bytes()).hexdigest(),
                positive_mints=len({r['mint'] for r in tags}),
                retained_cycles=support,
                cross_tab={a:{b:s.counts([r for r in obs if r['venue']==a and r['quote']==b])
                              for b in s.BANDS['quote']} for a in s.BANDS['venue']},
                target_reasons=costs,
                aligned_minus_comparison_percentage_points=rates)


if __name__=='__main__':
    text = json.dumps(build(),indent=2,sort_keys=True)+'\n'
    if sys.argv[1:]==['--record']:
        with OUT.open('x',encoding='utf8',newline='\n') as f:
            f.write(text)
    else:
        s.check(not sys.argv[1:] and text.encode()==OUT.read_bytes(), 'post-hoc receipt mismatch')
    print(text)
