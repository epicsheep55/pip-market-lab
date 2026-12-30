"""PIP-195. Verify available information and count the effects of deliberately invalid clocks."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from origin import *

DESIGN='e8548e1e84a382c024571dd185978025eec28f07e956b308b1f4bde34ef526c0'
BOUNDARY='683e23e656b04fa5d627938a8017e9b38502798119ad1b797b9d80632680cc62'

def decide(points):
    eligible=[(x,-i) for i,x in points.items() if x is not None and x>0]
    return -max(eligible)[1] if eligible else None

def tally(events,start,cutoff,clock='strict'):
    known=lambda t:t+H<cutoff or (clock=='equal' and t+H==cutoff)
    available=[e for e in events if known(e['observed'])]
    invalid=any(e['kind']=='unpriced' for e in available)
    closed=[e for e in available if e['net'] is not None and start<=e['observed']<cutoff]
    if clock=='decision':
        closed=[e for e in events if e['net'] is not None and start<=e['decision']<cutoff]
    if invalid:
        return None
    return sum(e['net'] for e in closed)

def audit(proto,events):
    records={}
    totals=Counter()
    mutations=Counter()
    evidence={}
    for basket in GROUPS:
        for p,phase in enumerate(STAGES[1:],1):
            base=proto['periods'][basket][p]
            key=basket+'/'+phase
            checks={}
            details=Counter()
            for n in range(6):
                when=move(base,n)
                cutoff=month_start(when)
                start=month_start(move(when,-1))
                right=month_start(move(when,1))
                stage=phase if n else STAGES[p-1]
                walls={k:{} for k in ('strict','decision','equal','future')}
                dates={}
                for i in ROLES:
                    history=events[basket,stage,i]
                    source=events[basket,phase,i]
                    for alg in ('strict','decision','equal'):
                        walls[alg][i]=tally(history,start,cutoff,clock=alg)
                    walls['future'][i]=tally(source,cutoff,right)
                    valid=walls['strict'][i]
                    details['role_months']+=1
                    details['unavailable']+=int(valid is None)
                    details['positive_scores']+=int(valid is not None and valid>0)
                    if valid is not None:
                        details['valid_role_months']+=1
                    for alg in ('decision','equal'):
                        other=walls[alg][i]
                        if other!=valid:
                            details[alg+'_score_changes']+=1
                            if valid is not None and other is not None:
                                details[alg+'_absolute_score_delta']+=abs(other-valid)
                    old=[e for e in history if start<=e['observed']<cutoff-H and e['net'] is not None]
                    pending=[e for e in history if start<=e['decision']<cutoff and e['observed']+H>=cutoff and e['net'] is not None]
                    canceled=[e for e in history if start<=e['observed']<cutoff-H and e['kind']=='no_entry']
                    at_hour=[e for e in pending if e['observed']+H==cutoff]
                    began_earlier=[e for e in old if e['decision']<start]
                    delayed=[e for e in pending if e['observed']>=cutoff]
                    if valid is not None:
                        require(sum(e['net'] for e in old)==valid)
                        require(sum(e['net'] for e in pending)-sum(e['net'] for e in began_earlier)==walls['decision'][i]-valid)
                    details['settled_in_month']+=len(old)
                    details['scored_sales']+=len(old) if valid is not None else 0
                    details['stopped_sales']+=sum(e['kind']=='stop' for e in old)
                    details['prior_month_starts_settling']+=len(began_earlier)
                    details['late_last_hour']+=len(at_hour)
                    details['late_stops']+=sum(e['kind']=='stop' for e in at_hour)
                    details['crossing_outcomes']+=len(delayed)
                    details['crossing_stops']+=sum(e['kind']=='stop' for e in delayed)
                    details['canceled_openings']+=len(canceled)
                    details['premature_positive']+=sum(max(0,e['net']) for e in pending)
                    details['premature_negative']+=sum(min(0,e['net']) for e in pending)
                    if pending or began_earlier or canceled or valid is None:
                        dates[i]=dict(pending=[(e['decision'],e['observed'],e['kind'],e['net']) for e in pending],
                                      carry_in=[(e['decision'],e['observed'],e['kind'],e['net']) for e in began_earlier],
                                      canceled=[e['decision'] for e in canceled],invalid=valid is None)
                    for amount in (-1_000_000_000,1_000_000_000):
                        changed=[]
                        for record in history:
                            if record['observed']+H>=cutoff:
                                changed.append(dict(record,net=amount,kind='time',closed=record['observed']))
                                mutations['outcomes_replaced']+=1
                            else:
                                changed.append(record)
                        require(tally(changed,start,cutoff)==valid,'future input leaked')
                        mutations['score_checks']+=1
                choices={k:decide(m) for k,m in walls.items()}
                for alg in ('decision','equal','future'):
                    details[alg+'_label_changes']+=int(choices[alg]!=choices['strict'])
                details['reviews']+=1
                details['cash']+=int(choices['strict'] is None)
                details['prior_phase']+=int(stage!=phase)
                checks[when]=dict(phase=stage,choices=choices,scores=walls,boundary_details=dates)
            records[key]=checks
            evidence[key]=dict(details)
            totals.update(details)
    return dict(totals=dict(totals),windows=evidence,months=records,mutations=dict(mutations))

def check():
    read(HERE/'Boundary.md',BOUNDARY)
    proto,books,events=load(DESIGN)
    proof=dict(origin=fingerprint(HERE/'origin.py'),method=fingerprint(HERE/'clock_check.py'),
               lead=DESIGN,critic=CRITIC,boundary=BOUNDARY,protocol=PROTOCOL,receipt=RECEIPT,memory=MEMORY)
    source_counts=Counter(e['kind'] for rows in events.values() for e in rows)
    part=Counter(e['kind'] for (g,p,i),rows in events.items() if p!='explore' for e in rows)
    combined=audit(proto,events)
    return dict(proof=proof,source_counts=dict(source_counts),evaluation_counts=dict(part),inventory=books,**combined)

if __name__=='__main__':
    result=check()
    print(write('Clock.json',result))
    print(result['totals'],result['mutations'])
    for key,months in result['months'].items():
        print(key,[tuple(x['choices'].values()) for x in months.values()])
