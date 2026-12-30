"""Independent two-date repeat-history checks. No price comparisons."""
from collections import Counter
from math import comb,prod
from pathlib import Path
from hashlib import sha256
import json


TAPE = ["ABCDE","AC","AFG","AHCG","AFG","AF","ABID","F","AFID","FI","AJIK","AFK","AK","AIK","","FI","","A"]
ROLES = ["A","BFHJ","CI","DK","EG"]


def prior_event(r):
    return (r["slot"],r["category"],r["asset"],r["quote"])


def events(records,n):
    selected = sorted((r for r in records if r["comparison"]=="cash"),
                      key=prior_event)
    grid = [dict() for _ in range(n)]
    alpha = {}
    roles = {}
    aliases = ["" for _ in range(n)]
    for r in selected:
        i,team,asset,quote = prior_event(r)
        assert type(i) is int and 0<=i<n and team not in grid[i]
        assert quote in ("USDT","USDC") and asset.endswith(quote) and len(asset)>len(quote)
        base = asset[:-len(quote)]
        grid[i][team] = (base,quote)
        aliases[i] += alpha.setdefault((team,base),chr(len(alpha)+65))
        roles.setdefault(team,len(roles))
    return selected, grid, aliases, roles


def tally(grid):
    assert len(grid)>=9
    seen = [{(team,base) for team,(base,quote) in date.items()} for date in grid]
    counts = [len(seen[i] & (seen[i-1] | seen[i-2])) for i in range(8,len(grid))]
    masks = prod(comb(len(date),hits) for date,hits in zip(seen[8:],counts))
    switches = [sum(any(t in prior and prior[t][0]==b and prior[t][1]!=q
                        for prior in grid[i-2:i]) for t,(b,q) in grid[i].items())
                for i in range(8,len(grid))]
    return counts,masks,switches


def anatomy(tape):
    owner = {letter:j for j,group in enumerate(ROLES) for letter in group}
    symbolic = [{owner[x]:(x,"USDT") for x in date} for date in tape]
    assert [len(x) for x in symbolic]==[len(x) for x in tape]
    counts,calendars,_ = tally(symbolic)
    freq = lambda seq:sorted(Counter("".join(seq)).values())
    return {"team_slots":[sorted(x) for x in symbolic],"full":freq(tape),
            "late":freq(tape[8:]),"choices":calendars,"new":counts[-2:]}


def synthetic():
    x = anatomy(TAPE+["B","ABE"])
    y = anatomy(TAPE+["B","AJG"])
    assert x.pop("new")==[0,2] and y.pop("new")==[0,1]
    assert x==y and x["choices"]==108
    assert [sum(k*k for k in x[s]) for s in ("full","late")]==[361,113]
    return dict(illustrative_only=True,appended=[["B","ABE"],["B","AJG"]],
                same_team_slots=True,common_mask_count=x["choices"],
                full_frequency=x["full"],late_frequency=x["late"],
                repeats_added=[2,1],union_size_18_to_20=[3,4])


def conclude(previous,current,certified_starts):
    assert certified_starts is True, "unverified coverage"
    old,g0,labels,roles = events(previous,18)
    assert len(roles)==len(ROLES) and labels==TAPE
    assert [sorted(roles[t] for t in date) for date in g0]==anatomy(TAPE)["team_slots"]
    now,g1,names,_ = events(current,20)
    assert [r for r in now if r["slot"]<18]==old and g1[:18]==g0
    counts,calendars,switches = tally(g1)
    assert counts[:10]==[4,2,2,3,2,2,0,1,0,0]
    ids = [{(team,x[0]) for team,x in date.items()} for date in g1[17:]]
    union = set()
    distinct = []
    for block in ids:
        union.update(block)
        distinct.append(len(union))
    assert distinct[0]==1 and len(g1[16])==0
    v = [distinct[i]+len(ids[i+1])-distinct[i+1] for i in (0,1)]
    assert v==counts[-2:]
    added = len(now)-len(old)
    assert sum(v)==1+added-distinct[2]<=min(added,1+added//2)
    incremental = Counter(k for block in ids[1:] for k in block)
    assert sum(k==2 for k in incremental.values())+int(bool(ids[0]&set(incremental)))==sum(v)
    assert all(type(r["minimum"]) in (int,float) and r["minimum"]>0 for r in now)
    return dict(prefix_identical=True,leaders=len(now),minimum_at_most_082=sum(r["minimum"]<=.82 for r in now),
                unique_team_base=len(set("".join(names))),new_width=[len(b) for b in ids[1:]],
                anonymized_new=names[-2:],exact_union_sizes=distinct,new_repeats=v,
                late_repeat_total=sum(counts),late_calendar_count=calendars,
                quote_switches=sum(switches),synthetic_check=synthetic())


def released(pair,certified):
    # Exact files and digests are supplied following release only.
    data = []
    for n,(name,digest) in zip((18,20),pair,strict=True):
        assert name==f"public-{n}.json"
        raw = (Path(__file__).resolve().parents[1]/"architecture"/"handoffs"/name).read_bytes()
        assert sha256(raw).hexdigest()==digest
        data.append(json.loads(raw.decode("utf-8-sig"))["records"])
    return conclude(*data,certified)


if __name__=="__main__":
    print(synthetic())
