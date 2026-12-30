"""Two independent constructions of the bounded synthetic control. No external inputs."""
from collections import Counter,defaultdict
from dataclasses import replace
from hashlib import sha256
import json,sys
from pathlib import Path

HOME=Path(__file__).resolve().parent
sys.path.insert(0,str(HOME))
from evidence import Evidence,decide,MAXIMUM
PLAN='038bc100dcc3ab3e3955ca792deb8fd40056d5d09fdffe7887f8e2f4e3c0fd89'
S,F,R,H=24,1,3,20
P=F+R
K=6
G=12

def check(ok,detail='control failure'):
    if not ok: raise AssertionError(detail)

def direct():
    """Enumerate gross arithmetic, keeping only in-scope net changes."""
    worlds={}
    for start in range(S-K,S+K+1):
        for gross in range(G+1):
            for credit in range(G+1):
                end=start-F-gross+credit
                other_end=H+gross-credit
                if abs(start-end-P)>K:continue
                event=Evidence(S,R,F,end,F,(start,H),(end,other_end),2)
                outcome=decide(event)
                check(outcome['evidence']=='coherent')
                world=(start,end,gross,credit)
                check(world not in worlds)
                worlds[world]=outcome['category']
    return worlds

def solve():
    """Independently invert the signed residual and generate every hidden gross pair."""
    results={}
    multiplicities=Counter()
    for residual in range(-2*K,2*K+1):
        for displacement in range(max(-K,residual-K), min(K,residual+K)+1):
            excess=displacement-residual
            other_change=R+excess
            if residual==0: label='agreement' if displacement==0 else 'cancel'
            elif displacement==0: label='debit_only'
            elif displacement==residual: label='start_only'
            else: label='both_visible'
            multiplicities[residual]+=1
            outgoing_floor=max(other_change,0)
            incoming_floor=max(-other_change,0)
            for common in range(G+1-abs(other_change)):
                world=(S+displacement,S-P+residual,outgoing_floor+common,incoming_floor+common)
                check(world not in results)
                results[world]=label
    check(multiplicities=={e:2*K+1-abs(e) for e in range(-2*K,2*K+1)})
    return results

def summarize(worlds):
    grouped=defaultdict(list)
    for (start,end,outgoing,credit),label in worlds.items():
        grouped[start,end].append((label,outgoing,credit))
        check(start+H==end+(H+outgoing-credit)+F)
        check(start==end+F+(outgoing-credit))
        check(outgoing==(start-end)-F+credit)
    size=2*K+1
    check(len(grouped)==size**2)
    projected=Counter()
    frequencies=Counter()
    for (start,end),rows in grouped.items():
        check(len({label for label,_,_ in rows})==1)
        check(len(rows)==G+1-abs(start-end-F))
        projected[rows[0][0]]+=1
        frequencies['equal' if end==S-P else 'different']+=1
    check(projected==dict(agreement=1,cancel=2*K,start_only=2*K,debit_only=2*K,both_visible=2*K*(2*K-1)))
    check(frequencies==dict(equal=size,different=size*(size-1)))
    check(len(worlds)==size*sum(G+1-abs(R+d) for d in range(-K,K+1)))
    return dict(distinct_net_pairs=len(grouped),distinct_gross_worlds=len(worlds),categories=dict(projected),
                endpoint_comparison=dict(frequencies),fewest_gross_alternatives=min(map(len,grouped.values())),
                most_gross_alternatives=max(map(len,grouped.values())))

def projections(worlds):
    views={
        'end':lambda b,a,o,i:(a,),
        'end_and_fee_and_consistency':lambda b,a,o,i:(a,F,b+H==a+H+o-i+F),
        'end_and_gross_out':lambda b,a,o,i:(a,o),
        'end_and_start':lambda b,a,o,i:(a,b),
        'end_and_net_debit':lambda b,a,o,i:(a,b-a),
        'end_and_change_elsewhere':lambda b,a,o,i:(a,(H+o-i)-H),
        'all_balances':lambda b,a,o,i:(b,H,a,H+o-i),
        'all_balances_and_gross_out':lambda b,a,o,i:(b,H,a,H+o-i,o),
        'all_balances_and_gross_in':lambda b,a,o,i:(b,H,a,H+o-i,i)}
    results={}
    for view,project in views.items():
        groups=defaultdict(list)
        for world in worlds:groups[project(*world)].append(world)
        nets=[len({(w[0],w[1]) for w in g}) for g in groups.values()]
        classes=[len({worlds[w] for w in g}) for g in groups.values()]
        flows=[len({(w[2],w[3]) for w in g}) for g in groups.values()]
        results[view]=dict(views=len(groups),unique_net=nets.count(1),unique_class=classes.count(1),
                           unique_gross=flows.count(1),max_net=max(nets),max_gross=max(flows))
    check(results['end']==results['end_and_fee_and_consistency'])
    for view in ('end_and_start','end_and_net_debit','end_and_change_elsewhere','all_balances'):
        check(results[view]==results['all_balances'])
        q=results[view]
        check(q['unique_net']==q['views']==q['unique_class'] and q['unique_gross']==0)
    for view in ('all_balances_and_gross_in','all_balances_and_gross_out'):
        check(results[view]['unique_gross']==len(worlds))
    check(results['end_and_gross_out']['max_net']>1)
    return results

def negatives():
    ref=Evidence(S,R,F,18,F,(S,H),(18,25),2)
    check(decide(ref)['category']=='debit_only')
    groups={
        'absent':[{k:None} for k in ('snapshot','allowance','planned_fee','ending','reported_fee','before','after',
                   'expected_count','same_subject_and_units','same_simulation')],
        'inconsistent':[dict(ending=-1),dict(before=(True,H)),dict(after=(18,25.)),dict(before=(S,MAXIMUM+1)),
            dict(expected_count=0),dict(expected_count=257),dict(expected_count=True),dict(expected_count=3),
            dict(after=(18,)),dict(before=(S,H,-1)),dict(before='missing'),dict(reported_fee=True),dict(reported_fee=2),
            dict(same_subject_and_units=False),dict(same_simulation=False),dict(before=None,reported_fee=2),
            dict(after=(17,26)),dict(after=(18,26)),dict(snapshot=True),dict(allowance=-1)],
        'unsupported_model':[dict(snapshot=3),dict(before=(3,41))]}
    for grade,variants in groups.items():
        for edits in variants:
            v=decide(replace(ref,**edits))
            check(v['evidence']==grade and v['category'] is None and v['chronology'] is None,grade)
    statuses=Counter()
    for ending in (18,20,22):
        for grade,adjustment in [('absent',dict(before=None)),('inconsistent',dict(reported_fee=0))]:
            outcome=decide(replace(ref,ending=ending,after=(ending,43-ending),**adjustment))
            check(outcome['comparison']=={18:'below',20:'equal',22:'above'}[ending] and
                  outcome['category'] is None and outcome['evidence']==grade)
            statuses[grade]+=1
    return dict(negative_cases={k:len(v) for k,v in groups.items()},unresolved_direction_checks=dict(statuses))

def witnesses(worlds):
    def observe(w):
        b,a,o,i=w
        return dict(start=b,end=a,gross_out_ex_fee=o,gross_in=i,remainder_end=H+o-i,
                    net_debit=b-a,category=worlds[w])
    same_end=[(22,18,3,0),(24,18,5,0),(25,18,6,0)]
    equal_end=[(24,20,3,0),(26,20,5,0),(22,20,1,0)]
    same_balances=[(24,18,5,0),(24,18,7,2)]
    check({worlds[w] for w in same_end}=={'start_only','debit_only','both_visible'})
    check({worlds[w] for w in equal_end}=={'agreement','cancel'})
    check(len({(b,H,a,H+o-i) for b,a,o,i in same_balances})==1 and len(set(same_balances))==2)
    split=[dict(deposit_part=3,unattributed_part=2),dict(deposit_part=5,unattributed_part=0)]
    check(all(sum(v.values())==same_balances[0][2] for v in split))
    chronology=Evidence(S,R,F,18,F,(22,H),(18,23),2)
    timeline=[decide(replace(chronology,time_order=t)) for t in ('earlier','unknown','later')]
    check({o['category'] for o in timeline}=={'start_only'})
    check({o['chronology'] for o in timeline}=={'earlier_snapshot_differs','unknown_order','simulation_older'})
    same_observation=Evidence(S,R,F,18,F,(S,H),(18,25),2)
    assumptions={str(a):decide(replace(same_observation,allowance=a))['category'] for a in (3,5)}
    check(assumptions=={'3':'debit_only','5':'agreement'})
    return dict(same_ending=list(map(observe,same_end)),expected_ending=list(map(observe,equal_end)),
                same_all_balances=list(map(observe,same_balances)),same_gross_allocation_options=split,
                chronology_options=timeline,allowance_sensitivity=assumptions)

def run():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    pins={p:sha256((HOME/p).read_bytes()).hexdigest() for p in ['Plan.md','evidence.py','check.py']}
    check(pins['Plan.md']==PLAN)
    gross=direct()
    reverse=solve()
    check(gross==reverse,'algebra and enumeration disagree')
    return dict(synthetic_only=True,reference=dict(snapshot=S,fee=F,allowance=R,remainder_initial=H,
                max_abs_start_or_debit_error=K,max_gross_component=G),counts=summarize(gross),observations=projections(gross),
                validation=negatives(),examples=witnesses(gross),sources=pins,forward_inverse_mismatches=0)

if __name__=='__main__':
    check(sys.argv[1:] in (['record'],['verify'],['check']))
    outcome=run()
    packet=(json.dumps(outcome,allow_nan=False,sort_keys=True,indent=2)+'\n').encode()
    dest=HOME/'Matrix.json'
    if sys.argv[1]=='record':
        with dest.open('xb') as f:f.write(packet)
    if sys.argv[1]!='check':check(dest.read_bytes()==packet,'receipt mismatch')
    print(outcome['counts'],outcome['observations'])
    print('SHA-256',sha256(packet).hexdigest())

