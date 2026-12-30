"""Replay the verified entry and exit arithmetic after shifting the selection by 23 minutes."""
import sys
from collections import Counter
from pathlib import Path
from math import ceil
from fractions import Fraction as F

sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import m, OLD, HERE, read, save, SHIFT, checked, run, public_reader, reverse


def ensure_schedule():
    references = [{k for j in range(16) for k in range(d+305+j*60,d+365+j*60)} for d in (0,SHIFT)]
    decisions = [set(range(d,d+300)) for d in (0,SHIFT)]
    minutes = [{d+240+j*60 for j in range(16)} for d in (0,SHIFT)]
    assert not references[0] & references[1] and not decisions[0] & decisions[1]
    assert not minutes[0] & minutes[1]
    assert max(references[0])+1+115==min(decisions[1]) and max(references[1])+56==45*60
    assert max(minutes[0])+60 <= min(decisions[1])
    assert all(len(r)==960 for r in references)
    return dict(break_seconds=115,unused_seconds=55,changed_clocks=1)


def shift(stream, full):
    for clock,event,line,node in stream:
        full[node['tag']] += 1
        if clock >= SHIFT:
            yield clock-SHIFT,event,line,node


def opening_budget(refs, extended, starts, spot, cut, name):
    per_byte = {'new':2575,'october':5080,'reuse':0}[name]
    wrapped = False
    rows = {}
    funds = m.BALANCE
    fee = m.network(spot)
    for i in sorted(refs,key=lambda i:(starts[i],i)):
        quote = m.acquire(refs[i][0],spot,cut)
        if isinstance(quote,str):
            rows[i] = dict(rank=i,status=quote)
            continue
        base = 170 if extended[i] else 165
        target = ceil(F((base+128)*per_byte*spot,m.LAM))
        bridge = ceil(F(293*per_byte*spot,m.LAM))
        charge = 0 if wrapped else bridge
        target_only = m.PRINCIPAL+target+2*fee
        reserve = target_only+charge
        approved = reserve<=min(m.CAP,funds)
        rows[i] = dict(rank=i,status='purchased' if approved else 'capacity',
                       target=target,bridge=charge,bridge_if_new=bridge,
                       target_only=target_only,reserve=reserve,buy_fee=fee)
        if approved:
            funds -= reserve-fee
            wrapped = True
            rows[i].update(basis=reserve-fee)
    return rows


def enrich(account, refs, marks, funding):
    additions = []
    for slot in account['slots']:
        rank = slot['rank']
        approved = funding[rank]
        assert ('basis' in approved)==('basis' in slot)
        if 'basis' not in slot:
            assert approved['status']==slot['reason']
            additions.append(dict(rank=rank))
            continue
        assert slot['basis']==approved['basis']
        assert slot['locked']==approved['target']+approved['bridge']
        tape = refs[rank]
        amount = m.acquire(tape[0],marks[0],account['cut'])
        stop_at = slot['request'] or 13
        gaps = Counter()
        missing = None
        at_signal = None
        for j in range(1,stop_at+1):
            result = m.sell(tape[j],amount,marks[j],account['cut'])
            if isinstance(result,str):
                gaps[result]+=1
                if account['coverage']=='strict':
                    missing = j
                    break
            elif j==slot['request']:
                at_signal = result-m.network(marks[j])-slot['basis']
        assert sum(gaps.values())==slot['gaps']
        if slot['outcome']=='missing_sale':
            missing = slot['deadline']
        if slot['outcome']=='sold':
            assert missing is None
        additions.append(dict(rank=rank,gaps=dict(gaps),missing_at=missing,signal_change=at_signal))
    assert account['cash']==m.BALANCE-account['paid']+account['received']
    assert account['cash']==m.BALANCE+account['closed_change']-account['open_debits']
    if account['open']:
        assert account['terminal'] is None
    return additions


def dated_cash(funding,views,prices,cut):
    """A refused attempt keeps cash. Only an affordable buy could generate a sale."""
    paid = sum(row.get('basis',0) for row in funding.values())
    outputs = []
    for kind in ('strict','observed'):
        for policy in ('clock','separate'):
            attempts = []
            for i in sorted(funding):
                row = funding[i]
                if 'basis' not in row:
                    attempts.append(dict(rank=i,outcome='no_entry',reason=row['status']))
                    continue
                amount = m.acquire(views[i][0],prices[0],cut)
                result = m.decide(views[i],prices,amount,cut,row['basis'],kind,policy)
                attempts.append(dict(rank=i,**result))
            cash = m.BALANCE-paid+sum(t.get('received',0) for t in attempts)
            pending = sum(t['outcome'] not in ('sold','no_entry') for t in attempts)
            outputs.append(dict(cut=cut,policy=policy,coverage=kind,paid=paid,attempts=attempts,
                                cash=cash,terminal=None if pending else cash))
    return outputs


def compute(label):
    clock = ensure_schedule()
    day,stream,audit = public_reader(label)
    full = Counter()
    stats,views,flags,starts = m.select(shift(stream,full))
    prior = read(OLD/(label+'.json'))['data']
    assert full==prior['counts']['tags'] and audit==prior['filters']
    assert sum(full.values())==audit['kept']
    prices = [day[SHIFT+300+j*60] for j in range(16)]
    p = prices[0]
    positions = []
    scenarios = []
    supplements = []
    pairs = []
    reversal = []
    coverage = []
    dated = []
    for cut in (75,150):
        purchasable = [(k,m.acquire(v[0],p,cut)) for k,v in views.items()]
        outcomes = Counter()
        for rank,amount in purchasable:
            if isinstance(amount,str):
                reversal.append(dict(rank=rank,cut=cut,error=amount))
                outcomes['no_entry']+=15
                continue
            check = reverse(views[rank][0],p,cut)
            f = m.network(p)
            rounded = 589_000+200*ceil(F(f,100))
            for state in check.values():
                pre = state['net_after_network']
                state['rounded_passed']=None if pre is None else pre+2*f>=rounded
            reversal.append(dict(rank=rank,cut=cut,required=589_000+2*f,rounded=rounded,**check))
            for j in range(1,16):
                cash = m.sell(views[rank][j],amount,prices[j],cut)
                outcomes[cash if isinstance(cash,str) else 'usable']+=1
        assert sum(outcomes.values())==45
        coverage.append(dict(cut=cut,states=dict(outcomes)))
        for setup in ('october','new','reuse'):
            funding = opening_budget(views,flags,starts,p,cut,setup)
            count = sum('basis' in v for v in funding.values())
            positions.append(dict(cut=cut,setup=setup,purchases=count,debited=sum(v.get('basis',0) for v in funding.values()),
                                  slots=[funding[k] for k in sorted(funding)]))
            if setup=='october':
                dated.extend(dated_cash(funding,views,prices,cut))
                continue
            for kind in ('strict','observed'):
                both = []
                for policy in ('clock','separate'):
                    row = m.replay(views,flags,starts,prices,setup,cut,kind,policy)
                    extras = enrich(row,views,prices,funding)
                    both.append(row)
                    scenarios.append(row)
                    supplements.append(dict(cut=cut,setup=setup,policy=policy,coverage=kind,checks=extras))
                x,y=both
                known = [b['after']-a['after'] for a,b in zip(x['slots'],y['slots'],strict=True)
                         if 'after' in a and 'after' in b]
                overall = cleaned = None
                if len(known)==3:
                    overall = sum(known)
                    assert overall==y['terminal']-x['terminal']
                    cleaned = overall-max([0,*known])
                pairs.append(dict(setup=setup,cut=cut,coverage=kind,priced=len(known),
                                  observed=sum(known) if known else None,difference=overall,without_best=cleaned))
    return dict(window=label,clock=clock,counts=stats,filters=dict(audit),full_tags=dict(full),
                admission=m.admission(p),passive_per_ticket=(m.PRINCIPAL*m.LAM//p)*prices[-1]//m.LAM-m.PRINCIPAL,
                portfolios=scenarios,checks=supplements,liquidation=coverage,pairs=pairs,
                funding=positions,reverse=reversal,october=dated)


def main():
    label = sys.argv[1]
    assert label in ('opening','late')
    method = checked()
    output = compute(label)
    assert method==checked()
    save(label+'.json',dict(proof=method,units='USD millionths',data=output))
    print('Completed isolated sample',label)


if __name__=='__main__':
    run(main)
