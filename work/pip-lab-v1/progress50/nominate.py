"""Lock all candidate picks before testing the returns. No trade or wallet imports."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import *
from collections import defaultdict
def comparison(byid):
    indexes={k:set((i,s)for i,s in enumerate(t) if s)for k,t in byid.items()}
    seen=defaultdict(list)
    check=[]
    for k in byid:
        seen[tuple(byid[k])].append(k)
        for j in byid:
            if k>=j:continue
            common=len(indexes[k]&indexes[j])
            union=len(indexes[k]|indexes[j])
            check.append(dict(a=k,b=j,same_nonempty=common,union=union,identical=indexes[k]==indexes[j],
                              different_times_or_names=union-common,share=(D(common)/union if union else None)))
    return list(seen.values()),check
def rows_for(byid,dates):
    return [dict(rule=k,decision_utc=v.iso(d),symbol=name) for k,picks in byid.items()
            for d,name in zip(dates,picks,strict=True)]
def nominate(manifest):
    book,_,old,market=module['inputs']()
    methods={k:load_rule(k,h) for k,h in manifest['rules'].items()}
    picks={k:[]for k in ('original',*methods)}
    dates=[]
    for stamp,name in old:
        assert stamp not in dates
        dates.append(stamp)
        original=name or None
        # Revalidate the old nominations against the same previous 168 hours.
        assert v.rank(v.history(book,stamp))[0]==original
        picks['original'].append(name)
        h={k:tuple(float(book[k][x].c)for x in range(stamp-168*v.H,stamp,v.H))for k in v.TICKERS}
        for key,fn in methods.items():
            a=fn(h.copy(),original)
            assert a in (*v.TICKERS,None) and (key.startswith('ideas/')or a in (original,None)),key
            picks[key].append(a or '')
    assert len(dates)==2056
    groups,pairs=comparison(picks)
    body=table(rows_for(picks,dates))
    pairbytes=table(pairs)
    return body,pairbytes,dict(seal=hashed(HERE/'Freeze.json'),archive=market,source=sha(body),pairs=sha(pairbytes),
     schedules=len(picks),unique=len(groups),evaluations=len(dates)*len(picks),nonempty={k:sum(bool(a)for a in val)for k,val in picks.items()},
     identical=[g for g in groups if len(g)>1],times=len(dates))
def main(mode):
    assert mode in ('save','verify')
    manifest=freeze()
    files=nominate(manifest)
    for n,b in zip(['Nominations.csv','Pairs.csv','Nominated.json'],[files[0],files[1],pack(files[2])],strict=True):
        print(n,keep(HERE/n,b,mode=='save'))
    print('Unique schedules',files[2]['unique'],'equal',files[2]['identical'])
if __name__=='__main__':main(*sys.argv[1:])
