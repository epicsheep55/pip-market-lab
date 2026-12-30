"""Third set of briefings. Reproduce the figures using closed handoffs or synthetic amounts only."""
from fractions import Fraction as Q
from itertools import combinations
from statistics import mean
from pathlib import Path
from hashlib import sha256
import json,csv,io
d=Path(__file__).resolve().parent.parent/'architecture'/'handoffs'
def inputs(m):
 x={}
 for k,(name,h) in m.items():
  b=(d/name).read_bytes()
  assert sha256(b).hexdigest()==h
  x[k]=list(csv.DictReader(io.StringIO(b.decode('utf-8-sig')))) if k=='flags' else json.loads(b,parse_float=Q)
 return x
old=inputs({"tick":["tick-06.json","2d9cb49ee01ae94ff3a5eb34d005871bd46ca41edf71a379548a0b7062664168"],"flags":["flags-06.csv","eb2af466bbeaa972a395875b1e5782ad11a17d322804bcc0ffe57f93943afdda"],"public":["public-10.json","ae9e66b08eca6c7e104073530abc2db02b2b853304333e26ad34a741855d8808"],"floors":["floors-10.json","afe876ac99e67c1cff5506c2575d4234b83132ec53e8c01ffbfa61ac6fccf2ca"],"repeats":["repeats-10.json","2648661944f3b6b471736d5ddf1422631d4f12183c662416892abe84c5fa8d67"]})
new=inputs({"tick":["tick-10.json","80b31a8413e125d8a2cc34e1a000ea5ef51b64a1703c967882b152f509a6abaa"],"flags":["flags-10.csv","ff898fce9e61ac5cbb906f39436d3781486f8151c7f7f0f71cea3cfc0ae165a6"],"public":["public-14.json","5f76036b1c50140e1a699b05c0bd8569a121e677452a3ba604e6409aaf2f7cbc"],"floors":["floors-14.json","145b0c6af1b28de73e45639e18e3024bb17abdbff513489a84f81c4d645270af"],"repeats":["repeats-14.json","cd25d8ca9717bce3c6196248e55cfdb6f7f2042d9947b6d34f4cbefe1549472c"]})

def by_team():
    out={}
    p=723662
    f=6129
    t=new['tick']['timing_rows']
    flags=[x for x in new['flags'] if x['flag']=='YES']
    assert len(t)==10 and len(flags)==38
    diffs=[];sizes=[];tied=[]
    for i,row in enumerate(t,1):
        group=[x for x in flags if int(x['start'])==i]
        original=[x for x in group if (x['base'],x['quote'],x['team'])==(row['base'],row['quote'],row['team'])]
        assert len(original)==1
        origin=original[0]
        sizes.append(len(group))
        rate=lambda x:Q('99.8')*Q(x['later_bid'])/Q(x['ask'])-100
        assert abs(rate(origin)-row['original']['net'])<Q(1,10**10)
        assert max(int(x['yes'])for x in group)==int(origin['yes'])
        peers=[x for x in group if x!=origin]
        if peers:
            diffs.append(rate(origin)-mean(map(rate,peers)))
            if any(x['yes']==origin['yes'] for x in peers):tied.append(diffs[-1])
    assert len(diffs)==9 and sum(x>0 for x in diffs)==8
    assert len(tied)==6 and sum(x>0 for x in tied)==5
    assert abs(mean(diffs)-Q('0.185940123339'))<Q(1,10**10)
    out['signals']=dict(sizes=sizes,peer_wins=8,peer_available=9,mean_pp=float(mean(diffs)),tied_pp=float(mean(tied)))
    panel={n:{r['comparison']:r['net']for r in x['public']['comparisons']}for n,x in [(10,old),(14,new)]}
    diff={k:(14*panel[14][k]-10*panel[10][k])/4 for k in ['cash','rank']}
    assert diff==dict(cash=Q('-.38648015775'),rank=Q('.01271140435'))
    out['edge']={k:float(v) for k,v in diff.items()}
    for k,count,one in [('all',6837,401),('voting',4514,319)]:
        x=new['floors'][k]
        assert x['slots']==14 and x['obs']==x['above']==count and x['minimum_rows']==one
        assert x['unknown']==x['within']==x['qualifying_pairs']==0
        assert x['tiers']==[dict(minimum=1,observations=one),dict(minimum=5,observations=count-one)]
    out['product']=dict(all_rows=6837,voting_rows=4514,at_most_cap=0)

    starts=[0,100,240,360,460,600,740,840]
    # One ticket outstanding in this separate illustration.
    assert 0<=820000-p<p
    valid=[ids for k in range(9) for ids in combinations(starts,k)
           if all(b-a>=121 for a,b in zip(ids,ids[1:]))]
    best=max(map(len,valid)); winners=[x for x in valid if len(x)==best]
    assert best==5 and len(winners)==4
    out['creatives']=dict(available_subsets=len(valid),maximum=best,maximizers=len(winners),pending=p)
    # A different synthetic balance for the execution desk, 84 minutes from sale.
    v=Q(6129,100000)
    entry=p+50000*v
    u=0;n=0;guard=1100000;maxU=0;maxN=0;maxW=0
    events=sorted((a+lag,op)for a in starts for lag,op in [(0,'open'),(101,'credit')])
    for _,op in events:
        if op=='open':
            maxW=max(maxW,10*entry+u+(guard+n)*v)
            u+=p;n+=100000 # reserve today's exit at purchase
            maxU=max(u,maxU);maxN=max(n+guard,maxN)
        else:u-=p+f
    assert (maxU,maxN,maxW)==(1447324,1900000,8064475)
    assert maxW-10000000*v==7451575 and u+n*v==0
    out['execution']=dict(quote_micros=maxU,native_lamports=maxN,total_micro_dollars=int(maxW))
    buys=[100,200]+[100]*6
    sales=[199]+[99]*6+[100]
    lots=[p*1000//x for x in buys]
    within=[q*x//1000 for q,x in zip(lots,sales)]
    delayed=[q*x//1000 for q,x in zip(lots,buys[1:])]
    advantage=[x-y for x,y in zip(delayed,within)]
    assert min(advantage)>0 and sum(advantage)==47041
    long=lots[0]*sales[-1]//1000
    gross=long+7*p-sum(within)
    assert gross==-314790 and gross+7*f==-271887
    out['critics']=dict(positive_delay_count=7,total_delay_micros=sum(advantage),long_minus_eight_gross_micros=gross,net_at_6129=gross+7*f)

    eq=(Q(2)-1)/2
    other=Q(2,4)-Q(3,4)
    assert eq==Q('.5') and other==Q('-.25')
    out['research']=dict(equal_pp=float(eq),reweighted_pp=float(other))
    faults=json.loads((d.parent.parent/'engineering'/'schedule_faults.json').read_bytes())
    assert len(faults['mutations'])==len({x['name']for x in faults['mutations']})==16
    assert all(r['rejectedBy']for r in faults['mutations'])
    s=faults['baseline']
    assert s['badPromotions']==0 and s['traces']==sum(s['outcomes'].values())==144
    out['engineering']=dict(reported_faults=16,reported_wrong_promotions=0,traces=s['traces'])
    return out

if __name__=='__main__':
    print(json.dumps(by_team(),indent=2))
