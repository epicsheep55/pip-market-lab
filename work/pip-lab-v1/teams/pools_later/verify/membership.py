"""Post-score roster intersections only. Public grouping values never leave memory."""
from pathlib import Path
from itertools import combinations
from collections import Counter,defaultdict
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import m, checked, save, read, sha, HERE, OLD, EARLY, public_reader, SHIFT, run


def rosters(stream, label):
    books = {diff:(defaultdict(lambda:[set() for _ in range(5)]),defaultdict(set),{}) for diff in (0,SHIFT)}
    for t,event in stream:
        if t>=SHIFT+300:
            break
        if 0<=t<300:
            shift = 0
        elif SHIFT<=t<SHIFT+300:
            shift = SHIFT
        else:
            continue
        buckets,counts,binding = books[shift]
        buckets[event.pool][(t-shift)//60].add(event.slot)
        counts[event.pool].add((event.slot,event.idx))
        binding[event.pool] = event.mint
    groups = {}
    for offset,(names,counts,assets) in books.items():
        chosen, metrics = m.rank(names,counts,assets)
        folder = HERE if offset else OLD
        prior = read(folder/(label+'.json'))['data']['counts']
        assert {k:prior[k] for k in metrics}==metrics
        assert len(chosen)==3
        groups[label+('_later' if offset else '_original')] = dict(pools=chosen,assets=[assets[p] for p in chosen])
    return groups


def counts(rosters,mode):
    bags = {k:set(rec[mode]) for k,rec in rosters.items()}
    assert all(len(v)==3 for v in bags.values())
    old = bags['opening_original'] | bags['late_original']
    current = bags['opening_later'] | bags['late_later']
    all_names = old|current
    instances = Counter(v for members in bags.values() for v in members)
    details = [dict(a=x,b=y,common=len(bags[x]&bags[y])) for x,y in combinations(sorted(bags),2)]
    return dict(distinct=len(all_names),selections=sum(instances.values()),earlier=len(old),
                later=len(current),new=len(current-old),overlap=len(current&old),
                repeated_names=sum(v>1 for v in instances.values()),frequency=dict(Counter(instances.values())),
                repeated_starts=sum(len(bags[k]&old) for k in ('opening_later','late_later')),
                shared_later=len(bags['opening_later']&bags['late_later']),pairs=details)


def effects(groups,label):
    previous = set(groups['opening_original']['pools'])|set(groups['late_original']['pools'])
    repeated = {i for i,p in enumerate(groups[label+'_later']['pools'],1) if p in previous}
    output = []
    for row in read(HERE/(label+'.json'))['data']['portfolios']:
        if row['coverage']!='strict':
            continue
        item = {k:row[k] for k in ('setup','cut','policy')}
        for name,flag in [('repeat',True),('other',False)]:
            positions = [e for e in row['slots'] if (e['rank'] in repeated)==flag]
            closed = [e['after'] for e in positions if e['outcome']=='sold']
            item[name] = dict(starts=len(positions),purchases=sum('basis' in e for e in positions),
                              closed=len(closed),known=sum(closed) if closed else None,
                              net=sum(closed) if closed and len(closed)==len(positions) else None)
        assert sum(item[k]['known'] or 0 for k in ('repeat','other'))==row['closed_change']
        output.append(item)
    return output


def main():
    proof = checked()
    # End the late stream before the opening helper changes shared projection metadata.
    _,late_stream,_ = public_reader('late')
    records = ((t,event) for t,event,_,_ in late_stream)
    selections = rosters(records,'late')
    records.close()
    late_stream.close()
    del records,late_stream
    sys.path.insert(0,str(EARLY))
    import revised
    opening = revised.base
    assert opening.encode(revised.design())==(EARLY/'Design-2.json').read_bytes()
    assert opening.p.table.ROWS['d']==[0]
    detail = Counter()
    early_stream = opening.join(opening.rows('o',detail),opening.rows('d',detail),detail)
    records = ((event.ts-opening.START,event) for event,line in early_stream if opening.canon(event,line)=='kept')
    selections.update(rosters(records,'opening'))
    records.close()
    early_stream.close()
    result = {kind:counts(selections,kind) for kind in ('pools','assets')}
    assert proof==checked()
    impact = {label:effects(selections,label) for label in ('opening','late')}
    save('Overlap.json',dict(proof=proof,groups=result,impact=impact,files={label:sha(HERE/(label+'.json'))
                                                    for label in ('opening','late')}))
    print('Rosters checked')


if __name__=='__main__':
    run(main)
