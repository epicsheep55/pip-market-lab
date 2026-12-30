"""Independent same-state group and identity accounting, based on anonymous staged fixtures."""
from pathlib import Path
import hashlib,json,sys
from collections import Counter
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
def read(tag):
    folder=HERE/'matrix'/tag
    assert (folder/'scratch/tests/test_age_matrix.py').read_bytes()==(HERE/'test_age_matrix.py').read_bytes()
    assert sha((folder/'offline.py').read_bytes())=='9f9e653d193e507b4a2f61d7fd34aa426d60e81f7e1bf0c64c698d8d0e4ca351'
    manifest=(HERE/tag/'Manifest.json' if tag!='baseline' else HERE.parent/'discovery_repair/revision2/both.json')
    raw=manifest.read_bytes()
    for name,h in json.loads(raw).items():
        assert sha((folder/'scratch'/name).read_bytes())==h
    data=(folder/'Frames.json').read_bytes()
    return dict(snapshot=sha(raw),matrix=sha(data)),json.loads(data)

def check(src,tgt):
    assert src.keys()==tgt.keys() and len(src)==1488
    overall=Counter()
    changes=Counter()
    bygroup={}
    examples={}
    def sizes(o):
        raw=o['lookups']
        assert all(0<x==y<=30 for x,y,_ in raw) and o['total']==o['distinct']==sum(x for x,_,_ in raw)
        assert o['raw']<=100
        return sorted([x for x,y,_ in raw],reverse=True)
    for k,old in src.items():
        new=tgt[k]
        cat,n,mode=k.split('/')
        before,after=map(sizes,(old,new))
        pieces=bygroup.setdefault(mode,Counter())
        for item in (overall,pieces):
            item['cases']+=1
            item['groups_before']+=len(before)
            item['groups_after']+=len(after)
            item['distinct_before']+=sum(before)
            item['distinct_after']+=sum(after)
            item['same_ordered_requests']+=int(old['lookups']==new['lookups'])
            item['fewer_groups']+=int(len(after)<len(before))
            item['fewer_ids']+=int(sum(after)<sum(before))
            item['largest_group_after']=max([*after,item['largest_group_after']])
            item['most_cached']=max(item['most_cached'],new['raw'])
        for key,failure in dict(extra_group=len(after)>len(before),extra_ids=sum(after)>sum(before),
                                group_unmatched=any(a>b for a,b in zip(after,before)),
                                extra_panel=new['panels']>old['panels'],
                                cache_larger=new['raw']>old['raw'],
                                valid_start_changed=(mode in ('fresh','boundary') and old!=new),
                                expired_only_admitted=(cat=='alone' and mode not in ('fresh','boundary')
                                    and (new['admitted'] or new['watch']))).items():
            if failure:
                changes[key]+=1
                examples.setdefault(key,k)
        if k in ('alone/1/expired','queue_top/1/expired','watch_due/0/cross','watch_rest/0/expired',
                 'quiet/0/expired','mixed/0/expired','mix/1/expired','old_raw/1/refresh',
                 'oversize/0/expired','mix_jup/1/expired','flow60/1/expired','jup31/1/expired'):
            examples[k]={'base':old,'test':new}
    return dict(scans=overall,violations=changes,by_phase=bygroup,examples=examples)

if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    assert sys.version_info[:2]==(3,12)
    b,ref=read('baseline')
    for tag in sys.argv[1:]:
        assert tag in ('candidate','revision2','revision3','revision4')
        c,t=read(tag)
        result=check(ref,t)
        result.update(source=b,target=c,fixture=sha((HERE/'test_age_matrix.py').read_bytes()),
                      protocol=sha((HERE/'Matrix.md').read_bytes()),checker=sha(Path(__file__).read_bytes()))
        raw=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
        dest=HERE/'matrix'/tag/'Comparison.json'
        if not dest.exists():
            with dest.open('xb') as f:f.write(raw)
        assert raw==dest.read_bytes()
        print(tag,sha(raw),result['scans'],result['violations'])
