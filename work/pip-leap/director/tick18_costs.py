"""Check closed public tick-18 timing and thresholds. Uses only two approved aggregate files."""
from collections import defaultdict
import csv
from fractions import Fraction as F
import hashlib
import io
import json
from pathlib import Path

D = Path(__file__).resolve().parent
FOLDER = D.parent/'architecture'/'handoffs'
EXPECTED = {'tick-18.json': 'd75220fdc2da144d0274f7a4a97907eeff7c51bd93216041610210b8589505f6',
            'flags-18.csv': '072c54c8d213204089d4cff682b2c55d094977c35f7708d343993f0b15b727ce'}
RETAIN = F(499,500)


def read(name):
    raw = (FOLDER/name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != EXPECTED[name]:
        raise ValueError('unexpected release')
    return raw.decode('utf-8-sig')


def mean(values):
    values = list(values)
    if not values:
        return None
    return sum(values, F()) / len(values)


def rounded(x):
    return None if x is None else round(float(x),12)


def score(start_ratios):
    # One hypothetical equal-weight choice per active start.
    ratios = list(start_ratios)
    if not ratios:
        return dict(active=0)
    avg = mean(ratios)
    assert avg > 0
    return dict(active=len(ratios), positives=sum(a*RETAIN>1 for a in ratios),
                mean_net_percent=rounded(100*(RETAIN*avg-1)),
                mean_gross_percent=rounded(100*(avg-1)),
                strict_cost_below_bps=rounded(10000*(1-1/avg)),
                nonnegative_cost_could_beat_cash=avg>1)


def conditional_hits(buckets, count):
    # Pure combinatorial benchmark. Fixed row labels. Independent uniform
    # draws within active starts. No exchangeability of real picks is assumed.
    masses = [F(1)]
    for rows in buckets:
        hit = F(sum(a*RETAIN>1 for a in rows), len(rows))
        p = [F()]*(len(masses)+1)
        for j,m in enumerate(masses):
            p[j] += m*(1-hit)
            p[j+1] += m*hit
        masses = p
    assert sum(masses)==1
    return dict(expected=str(sum(i*p for i,p in enumerate(masses))),
                at_least_observed=str(sum(masses[count:])),
                exactly_observed=str(masses[count]), actual=count)


def verify_report():
    import statistics
    feeds = list(csv.DictReader(io.StringIO(read("flags-18.csv"))))
    timing=json.loads(read("tick-18.json"),parse_float=F)["timing_rows"]
    slots=defaultdict(dict)
    for row in feeds:
        if row["flag"]!="YES":
            continue
        assert F(row["minimum"]) > F(82,100)
        idx=int(row["start"])
        lookup=(row["base"],row["quote"],row["team"])
        assert lookup not in slots[idx]
        ask=F(row["ask"])
        sale=F(row["later_bid"])
        assert sale>0 and ask>0
        ratio=sale/ask
        assert abs(F(row["net_pct"])-100*(RETAIN*ratio-1)) < F(1,10**9)
        slots[idx][lookup]=(ask,sale,ratio)
    assert len(slots)==16 and sum(map(len,slots.values()))==63
    first,second,bases={},{},{}
    for r in timing:
        i=r["slot"]+1
        assert i not in first
        key=(r["base"],r["quote"],r["team"])
        ask,sale,_=slots[i][key]
        assert r["symbol"]==r["base"]+r["quote"]
        assert ask==r["ask"] and sale==r["sale"]["value"]
        assert r["delay"]["status"]==r["sale"]["status"]=="seen"
        assert not (r["delay"]["subsequent_dispute"] or r["sale"]["subsequent_dispute"])
        for arm,offset in (("delay",60),("sale",900)):
            src=r[arm]["at"]-r["decision"]
            stamp=r[arm]["receipt"]-r["decision"]
            assert offset<=src<=offset+90 and offset<=stamp<=offset+120
        first[i]=sale/ask
        second[i]=sale/r["delay"]["value"]
        bases[i]=r["base"]
        for value,name in ((first[i],"original"),(second[i],"delayed")):
            assert abs(100*(RETAIN*value-1)-r[name]["net"])<F(1,10**9)
    assert set(slots)==set(first)==set(second)==set(range(1,19))-{11,12}
    combined={i:[p[2] for p in v.values()] for i,v in slots.items()}
    results={}
    for label,key in (("prefix",lambda i:i<=12),("added",lambda i:i>12),
                      ("all",lambda i:True)):
        subset=[i for i in sorted(first) if key(i)]
        flags=[v for i in subset for v in combined[i]]
        unweighted=[mean(combined[i]) for i in subset]
        first_set=[first[i] for i in subset]
        second_set=[second[i] for i in subset]
        results[label]=dict(pooled=score(flags), equal_start=score(unweighted),
                            top=score(first_set), delayed=score(second_set))
    diffs={i:100*RETAIN*(second[i]-first[i]) for i in first}
    relative={i:100*RETAIN*(first[i]-mean(combined[i])) for i in first}
    relative_deletion={i:rounded(mean(x for j,x in relative.items() if j!=i)) for i in first}
    flips=[i for i in sorted(diffs) if mean(x for j,x in diffs.items() if j!=i)<0]
    by_asset={a:rounded(mean(x for i,x in diffs.items() if bases[i]!=a))
              for a in sorted(set(bases.values()))}
    wins=lambda a: {i for i,v in a.items() if v*RETAIN>1}
    A,B=wins(first),wins(second)
    assert A=={1,2,4,6} and B=={1,2,3,4} and flips==[3,9]
    n=len(A)
    results["hits"]=conditional_hits(combined.values(),n)
    results["widths"]={i:len(v) for i,v in combined.items()}
    results["leader_wins"]=dict(first=sorted(A),delayed=sorted(B))
    results["delay"]=dict(mean_pp=rounded(mean(diffs.values())),
                          median_pp=rounded(statistics.median(diffs.values())),
                          improved=sum(x>0 for x in diffs.values()),
                          tied=sum(x==0 for x in diffs.values()),
                          singleton_omissions_reversing_mean=flips,
                          by_excluded_base_pp=by_asset,
                          equal_name_mean_pp=rounded(mean(
                             mean(x for i,x in diffs.items() if bases[i]==a)
                             for a in set(bases.values()))))
    results["relative"]=dict(first_vs_all_pp=rounded(mean(relative.values())),
                             min_without_one_pp=min(relative_deletion.values()),
                             max_without_one_pp=max(relative_deletion.values()),
                             flip_origins=[i for i,v in relative_deletion.items() if v<0])
    return results


if __name__=="__main__":
    print(json.dumps(verify_report(),sort_keys=True,indent=2))
