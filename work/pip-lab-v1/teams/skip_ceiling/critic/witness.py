"""PIP-187. Adversarial arithmetic only, without any actual prices or scanner records."""
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
sys.path.insert(0,str(HERE))
from bounds import best,exhaustive,round_one

PINS={
    'teams/week_reference/Plan.md':'95e1c3ac877895ea9cc364866cb45fe7f4c54aea73354d24bbeb42a5c41cc399',
    'engine/sim.py':'af0d9e1b74ff1176ac8db60feec80e2b5360134c3eb1351d44a373883af1b450',
    'teams/skip_ceiling/Plan.md':'c62b23d7da0a47e91f8f8435e7767fc48948a0b2f5af4576e3f5ffb0077df4fa',
    'teams/skip_ceiling/Schema.md':'fdec38ea192117273a237a1b12870e74749713ee62f824b99e6bac9ce90e2244',
    'teams/skip_ceiling/critic/bounds.py':'1a0d91a7b45a78af6e30aea95fb92677315cf685153f293be835c9024bf18ccb'}


def complete(rows):
    n=len(rows)
    answer=best(rows,100)
    count=answer['ordinary_profit_count']
    k=answer['chosen_count']
    total=answer['amount']
    strongest=max(0,max(rows)) if n>=100 else None
    data=dict(all_net=sum(rows),wins=sum(r>0 for r in rows),flat=rows.count(0),losses=sum(r<0 for r in rows),
              count_shortfall=max(0,100-n),maximum_profitable_count=count,
              minimum_losses_removed=answer['drop_losses'],minimum_removed_at_100=answer['min_deletions_at_least_min'],
              profitable_count_shortfall=max(0,100-count),best_count=k,best_net=total,
              strict_shortfall=max(0,1-total) if k is not None else None,best_gain=strongest,
              without_best=answer['profit_after_best'],remaining_count=k-int(strongest>0) if k is not None else None)
    if n>=100:
        assert (count>=100)==(total>0)
        assert (total>0)==(answer['exact_min']>0)
        assert (total>0)==(data['strict_shortfall']==0)
        assert data['best_net']-data['best_gain']==data['without_best']
    return data


def release(records):
    # A record holds only its synthetic status and two candidate amounts.
    valid=[]
    first=None
    for i,(tag,base,higher) in enumerate(records):
        if tag in ('time','stop'):
            assert type(base) is int and type(higher) is int and higher<=base
            valid.append((base,higher))
        else:
            assert tag in ('canceled','unresolved') and base is None and higher is None
            if first is None:
                first=i
    intact=first is None
    return dict(status='COMPLETE' if intact else 'UNRESOLVED',scheduled=len(records),closed=len(valid),
                prefix=len(valid) if intact else first,
                standard=complete([row[0] for row in valid]) if intact else None,
                higher=complete([row[1] for row in valid]) if intact else None)


def edges():
    unknown=complete([15]*99)
    assert unknown['all_net']==1485 and unknown['count_shortfall']==1
    assert unknown['maximum_profitable_count']==99 and unknown['minimum_removed_at_100'] is None
    assert all(unknown[k] is None for k in ('best_count','best_net','best_gain','strict_shortfall',
                                           'without_best','remaining_count'))
    empty=complete([])
    assert empty['count_shortfall']==100 and empty['maximum_profitable_count']==0
    assert empty['minimum_losses_removed'] is None
    zero=complete([0]*101)
    assert zero['best_count']==100 and zero['best_gain']==0 and zero['remaining_count']==100
    assert zero['maximum_profitable_count']==0 and zero['strict_shortfall']==1
    assert zero['minimum_losses_removed'] is None and zero['without_best']==0
    losses=complete([-1]*102)
    assert losses['best_net']==losses['without_best']==-100 and losses['strict_shortfall']==101
    assert losses['minimum_losses_removed'] is None and losses['remaining_count']==100
    boundary=complete([99]+[-1]*99)
    assert boundary['best_net']==0 and boundary['strict_shortfall']==1
    assert boundary['maximum_profitable_count']==99 and boundary['minimum_losses_removed']==1
    assert boundary['minimum_removed_at_100'] is None and boundary['profitable_count_shortfall']==1
    single=complete([100]+[-1]*99)
    assert single['best_net']==1 and single['strict_shortfall']==0 and single['without_best']==-99
    assert single['maximum_profitable_count']==100 and single['minimum_removed_at_100']==0
    ties=complete([7,7]+[0]*99)
    assert ties['best_count']==100 and ties['maximum_profitable_count']==101
    assert ties['without_best']==7 and ties['remaining_count']==99
    many=complete([1]*101+[-1]*20+[-1000])
    assert many['best_count']==101 and many['best_net']==101
    assert many['maximum_profitable_count']==121 and many['minimum_removed_at_100']==1
    assert many['remaining_count']==100 and many['without_best']==100
    drop=best([10,-1,-1,-1,-20],2)
    assert (drop['amount'],drop['chosen_count'],drop['ordinary_profit_count'],drop['drop_losses'])==(9,2,4,1)
    # With ties the identity can change while sums stay fixed. Choose the earlier sale.
    pick=sorted(range(101),key=lambda i:(-[7,7,*([0]*99)][i],i))[:100]
    assert pick==list(range(100))
    witness=[('time',12000,1000)]*101
    interrupted=[release(witness[:p]+[(bad,None,None)]+witness[p:]) for bad,p in (
        ('canceled',0),('canceled',3),('canceled',101),('unresolved',101))]
    assert [c['prefix'] for c in interrupted]==[0,3,101,101]
    assert all(c['closed']==101 and c['scheduled']==102 and c['status']=='UNRESOLVED'
               and c['standard'] is None and c['higher'] is None for c in interrupted)
    good=release(witness)
    assert good['standard']['best_net']==1212000 and good['higher']['best_net']==101000
    return dict(short=unknown,flat=zero,all_losses=losses,tie=boundary,concentrated=single,
                tied_top=ties,many=many,canceled_or_unresolved=interrupted)


def stress():
    first=[round_one(420000,1042739/1000000,k) for k in (False,True)]
    second=[round_one(620000,1030248/1000000,k) for k in (False,True)]
    assert first==[10000,1181] and second==[10001,-18]
    higher=-18
    assert first[0]<second[0] and first[1]>second[1]
    original=complete([first[0],second[0]]+[9000]*99)
    stressed=complete([first[1],second[1]]+[1]*99)
    assert original['best_count']==101 and stressed['best_count']==100
    assert stressed['best_net']==1280 and stressed['all_net']==stressed['best_net']+higher
    return dict(first_order=first,second_order=second,more_expensive_best_count=stressed['best_count'],
                standard_best_count=original['best_count'])


def run():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
    for filename,expected in PINS.items():
        assert sha256((LAB/filename).read_bytes()).hexdigest()==expected
    totals=exhaustive()
    assert totals==dict(inventories=3432,subsets=294295,thresholds=24453)
    record=dict(synthetic_only=True,script=sha256(Path(__file__).read_bytes()).hexdigest(),
                methods=PINS,exhaustive=totals,cases=edges(),cost_ranking=stress())
    payload=(json.dumps(record,sort_keys=True,indent=2)+'\n').encode('ascii')
    path=HERE/'Proof.json'
    if not path.exists():
        with path.open('xb') as target:
            target.write(payload)
    assert payload==path.read_bytes()
    print(sha256(payload).hexdigest())


if __name__=='__main__':
    run()
