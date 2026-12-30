"""Additional count of in-window events and predecessor timing. No pricing changes."""
import sys
from collections import Counter,defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import m, SHIFT, HERE, public_reader, checked, save, read, sha, run


def main():
    label=sys.argv[1]
    assert label in ('opening','late')
    checked()
    packet=read(HERE/(label+'.json'))['data']
    _,stream,source=public_reader(label)
    slots=defaultdict(lambda:[set() for _ in range(5)])
    pairs=defaultdict(set)
    views,prior,assets={},{},{}
    chosen=None
    stats=Counter()
    for second,event,_,_ in stream:
        offset=second-SHIFT
        if offset<0:
            stats['before']+=1
            continue
        if offset>=1265:
            stats['unused_tail']+=1
            continue
        stats['in_scope']+=1
        p=event.pool
        if offset<300:
            slots[p][offset//60].add(event.slot)
            pairs[p].add((event.slot,event.idx))
            assets[p]=event.mint
            prior[p]=offset
            continue
        if chosen is None:
            chosen,details=m.rank(slots,pairs,assets)
            assert {k:packet['counts'][k] for k in details}==details
        if p not in chosen:
            continue
        band=(offset-305)//60
        if 0<=band<=15 and (p,band) not in views:
            assert 0<=prior[p]<=offset
            assert 305+60*band<=offset<365+60*band
            views[p,band]=offset
            stats['with_predecessor']+=1
        prior[p]=offset
    assert stats['in_scope']+stats['unused_tail']==sum(packet['counts']['tags'].values())
    assert stats['before']+stats['in_scope']+stats['unused_tail']==source['kept']
    assert stats['with_predecessor']==48-sum(r.get('absent',0) for r in packet['counts']['quality'])
    sequence=sorted(range(1,4),key=lambda i:(views.get((chosen[i-1],0),10**5),i))
    visible_delays=0
    for record in packet['portfolios']:
        for position in record['slots']:
            j=position.get('request')
            if j is None or position['outcome']!='sold':
                continue
            p=chosen[position['rank']-1]
            assert 61<=views[p,j+2]-views[p,j]<=179
            visible_delays+=1
    save('Window-'+label+'.json',dict(predecessors=dict(stats),rank_order=sequence,
                      repeated_delay_checks=visible_delays,source=sha(HERE/'clock_check.py'),
                      proof=sha(HERE/'After.json')))
    print('Supplementary window counts checked',label)


if __name__=='__main__':
    run(main)
