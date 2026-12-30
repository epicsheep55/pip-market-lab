"""Funded ceiling only. All hindsight schedules are an impossibility check, never a policy."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from panel import HERE,D,WINDOWS,load,h,need,read,save,days
from capacity import schedule,signal
from constraint import BOUNDS
from itertools import combinations,product
from fractions import Fraction
from collections import namedtuple
from datetime import date
import json

SCOPE='be3c290d57b58a8bafd0d5a0b71f7367d0806d69998e538c0530a06c41b0a0be'
WITNESS='a94be55e1a514208d42ffc66e72b9580eb37f70e4cca7e5d778c6713062e0bc4'
CASES={'standard':(20,3100),'stress':(50,6200)}
Ticket=namedtuple('Ticket','open name exit at_open payout')
START=8_000_000
PRINCIPAL=620_000

def events(px,offers,reasons,bp):
    by_id=[]
    by_date={}
    for t,lots in sorted(offers.items()):
        if not lots:
            continue
        by_date[t]=[]
        for s,x,early in lots:
            cost=px[s][t].o
            action=reasons[t,s]
            value=px[s][x].o if early else Fraction(cost*85,100) if action=='low' else px[s][x].c
            paid=(PRINCIPAL*value*(10_000-bp)**2)//(cost*10_000**2)
            by_date[t].append(len(by_id))
            by_id.append(Ticket(t,s,x,early,paid))
    return by_date,by_id

def fit(by_date,items,debit):
    # A larger cash balance dominates any lower cash state with identical open lots
    # and purchase count. Count all prior purchases, including unsold positions.
    front={((),0):(START,0)}
    peak=1
    transitions=0
    for t,offers in by_date.items():
        possible={}
        nxt={}
        for (current,n),(cash,bits) in front.items():
            if current not in possible:
                live=tuple(i for i in current if items[i].exit>t or
                           (items[i].exit==t and not items[i].at_open))
                credit=sum(items[i].payout for i in current if i not in live)
                exclude={items[i].name for i in current if items[i].exit>=t}
                eligible=[i for i in offers if items[i].name not in exclude]
                branches=[]
                for size in range(1+min(3-len(live),len(eligible))):
                    for add in combinations(eligible,size):
                        branches.append((size,live+add,sum(1<<i for i in add)))
                possible[current]=(credit,len(live),branches)
            credit,still,branches=possible[current]
            free=cash+credit
            settled=free+still*debit
            for k,hold,mask in branches:
                if k and (debit>min(820_000,settled//10) or k*debit>free):
                    break
                transitions+=1
                key=(hold,n+k)
                new=free-k*debit
                if key not in nxt or new>nxt[key][0]:
                    nxt[key]=new,bits|mask
        front=nxt
        peak=max(peak,len(front))
    optimal=max(front,key=lambda q:q[1])
    mask=front[optimal][1]
    answer=[(j.open,j.name) for i,j in enumerate(items) if mask>>i&1]
    need(len(answer)==optimal[1])
    return answer,peak,transitions

def toy():
    a,b,c=[date(2026,1,5)+n*D for n in (0,7,14)]
    checks=0
    for first,early,paid in product((0,500_000,1_000_000),(True,False),(0,850_000)):
        items=[Ticket(a,'A',b,early,first),Ticket(a,'B',b,True,first),
               Ticket(a,'C',a,False,first),Ticket(b,'A',b,False,paid),
               Ticket(b,'D',b,False,paid),Ticket(b,'E',b,False,paid),
               Ticket(c,'A',c,False,paid),Ticket(c,'B',c,False,paid),Ticket(c,'D',c,False,paid)]
        offers={a:[0,1,2],b:[3,4,5],c:[6,7,8]}
        for debit in (626_200,632_400):
            feasible=0
            for bits in range(1<<len(items)):
                picked=[job for i,job in enumerate(items) if bits>>i&1]
                valid=True
                for t in (a,b,c):
                    blocked=[job.name for job in picked if job.open<=t<=job.exit]
                    active=[job for job in picked if job.open<=t<=job.exit and not (job.exit==t and job.at_open)]
                    settled=START+sum(job.payout-debit for job in picked if job.exit<t or (job.exit==t and job.at_open))
                    if len(set(blocked))!=len(blocked) or len(active)>3 or (
                        any(job.open==t for job in picked) and debit>min(settled//10,820_000)):
                        valid=False
                if valid:
                    feasible=max(feasible,len(picked))
            result,_,_=fit(offers,items,debit)
            need(len(result)==feasible,'brute-force funding check')
            checks+=1
    return checks

def simulate_sequence(px,start,end,mode,picks,bp,fee):
    # Replay a witness directly from prices, without using the optimizer's expiry table.
    free=realized=START
    debit=PRINCIPAL+2*fee
    positions={}
    sold=set()
    entered=[]
    def exit_at(s,p):
        nonlocal free,realized
        cost=positions.pop(s)
        amount=int(PRINCIPAL*Fraction(p,cost)*Fraction(10_000-bp,10_000)**2)
        free+=amount
        realized+=amount-debit
        sold.add(s)
    for t in days(start,end):
        sold.clear()
        for s in sorted(positions):
            if 100*px[s][t].o<=85*positions[s]:
                exit_at(s,px[s][t].o)
        if t.isoweekday()==1 and t+7*D<=end:
            decision=signal(px,t,mode)
            for s in sorted(positions):
                if s not in decision['stay']:
                    exit_at(s,px[s][t].o)
            for s in decision['entry']:
                if (t,s) not in picks:
                    continue
                need(s not in sold and s not in positions and len(positions)<3,'inadmissible certificate')
                if debit>min(free,820_000,realized//10):
                    return [str(t),s]
                free-=debit
                positions[s]=px[s][t].o
                entered.append((t,s))
        for s in sorted(positions):
            if 100*px[s][t].l<=85*positions[s]:
                exit_at(s,Fraction(positions[s]*85,100))
        if t==end-D:
            for s in sorted(positions):
                exit_at(s,px[s][t].c)
        need(free>=0 and free+len(positions)*debit==realized)
    need(entered==picks and not positions)
    return None

def check():
    read(HERE/'Funding.md',SCOPE)
    before=json.loads(read(HERE/'Witness.json',WITNESS))
    need(before['bounds']==BOUNDS)
    price,_=load()
    results=dict(scope=SCOPE,witness=WITNESS,program=h(HERE/'funded.py'),toy_examples=toy(),limits={})
    for name,row in before['results'].items():
        window,mode=name.split('/')
        left,right=WINDOWS[window]
        raw=[(date.fromisoformat(t),s) for t,s,_,_ in row['certificate']]
        _,offers,reasons=schedule(price,left,right,mode)
        for cost,(bp,fee) in CASES.items():
            rejected=simulate_sequence(price,left,right,mode,raw,bp,fee)
            states=steps=0
            if rejected:
                offers_by_date,events_by_id=events(price,offers,reasons,bp)
                picks,states,steps=fit(offers_by_date,events_by_id,PRINCIPAL+2*fee)
                need(simulate_sequence(price,left,right,mode,picks,bp,fee) is None,'funding violation')
            else:
                picks=raw
            need(len(picks)<=row['max_sales'])
            results['limits'][name+'/'+cost]=dict(
                count=len(picks),structural_bound=row['max_sales'],initial_witness_rejected_at=rejected,
                peak_states=states,transitions=steps,
                evidence=[(str(t),s) for t,s in picks])
            print(name,cost,len(picks),states,steps,rejected,flush=True)
    return results

if __name__=='__main__':
    print(save('Funded.json',check()))
