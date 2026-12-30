"""Event-based account replay. Charge an entry only after its scheduled opening exists.
Settlement stays pending until the first decision strictly after its exit hour.
"""
import runpy
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
m=SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name('mechanics.py'))))
need=m.need
POLICIES=('fixed','fallback')
def timestamp(i,origin):return i*m.HOUR+origin

def events(trades,attempt,fee):
    out=dict(first_attempt=attempt,first_42=None,first_return=None,first_same=None,first_cross=None,
             after_cross=None,later_62=0,crossings=0)
    floor=10*(m.REGULAR+fee)
    first_name=None
    for row in trades:
        when=row['decision']
        if row['ticket']==42:
            if first_name is None:
                first_name=row['symbol']
                out['first_42']=when
            before=row['cash_before']
            if row['net'] is not None and before<floor<=before+row['net']:
                out['crossings']+=1
                if out['first_cross'] is None:out['first_cross']=row['exit']
        elif first_name is not None:
            out['later_62']+=1
            if out['first_return'] is None:out['first_return']=when
            if first_name==row['symbol'] and out['first_same'] is None:out['first_same']=when
            if out['first_cross'] is not None and out['after_cross'] is None:
                need(out['first_cross']<when)
                out['after_cross']=when
    return out

def simulate(data,schedule,end,case,rule,policy,*,origin,opening=m.STARTING_CASH):
    need(policy in POLICIES and rule in m.RULES)
    terms=m.TERMS[case]
    bp,fee,rent=terms
    cash=opening
    paid=set()
    pending=None
    blocks=dict(frozen=0,occupied=0,late=0,quiet=0,selected=0)
    sizes={tag:dict(tested=0,passed=0,blocked=0,missing_fill=0,bought=0,sold=0,wins=0,
                    stops=0,duration_hours=0) for tag in ('62','42')}
    trades=[]
    decisions=[]
    first_attempt=None
    def evaluated(cents,failures):
        count=sizes[str(cents)]
        count['tested']+=1
        count['blocked' if failures else 'passed']+=1
    def log(code,name=None,proof=None):
        blocks[code]+=1
        decisions.append((when,code,cash,tuple(sorted(paid)),name,proof))
    for i,candidates in schedule:
        when=timestamp(i,origin)
        if pending is not None:
            due,credit=pending
            if i<=due:
                log('occupied')
                continue
            if credit is None:
                log('frozen')
                continue
            cash+=credit
            pending=None
        if i+49>=end:
            log('late')
            continue
        name=candidates[rule]
        if name is None:
            log('quiet')
            continue
        dep=0 if name in paid else rent
        chosen,errors,secondary=m.choice(cash,dep,terms,policy=='fallback')
        log('selected',name,errors)
        evaluated(62,errors)
        if secondary is not None:
            if first_attempt is None:first_attempt=when
            evaluated(42,secondary)
            need(errors==('ten_percent',))
        if chosen is None:continue
        ticket=chosen//(m.UNIT//100)
        bucket=sizes[str(ticket)]
        entry=i+1
        g=data[name]
        if not g.o[entry]:
            bucket['missing_fill']+=1
            continue
        debit=chosen+fee+dep
        need(10*debit<=cash and debit<=m.LIMIT)
        t=dict(symbol=name,decision=when,entry=timestamp(entry,origin),entry_price=g.o[entry],
               deposit=dep,debit=debit,ticket=ticket,cash_before=cash,exit=None,exit_price=None,
               gross=None,net=None,duration=None)
        cash-=debit
        paid.add(name)
        bucket['bought']+=1
        due,reason,px,gross,low=m.closure(g,entry,chosen,dep,terms)
        need(entry<due<=entry+48 and due<end)
        t['reason']=reason
        if gross is not None:
            t.update(exit=timestamp(due,origin),exit_price=px,gross=gross,net=gross-fee-debit,duration=due-entry)
            bucket['sold']+=1
            bucket['wins']+=int(t['net']>0)
            bucket['stops']+=int(reason=='stop')
            bucket['duration_hours']+=due-entry
        pending=(due,None if gross is None else gross-fee)
        trades.append(t)
    resolved=pending is None or pending[1] is not None
    if resolved and pending is not None:cash+=pending[1]
    counters={k:sum(q[k]for q in sizes.values())for k in ('bought','sold','wins','stops','duration_hours')}
    sold=counters['sold']
    total_p=sum(t['ticket']for t in trades)*(m.UNIT//100)
    total_g=sum(t['gross'] for t in trades if t['gross'] is not None)
    total_f=(sold+len(trades))*fee
    total_d=len(paid)*rent
    need(cash==opening+total_g-total_p-total_f-total_d,'cash partition')
    need(total_d==sum(t['deposit']for t in trades),'setup partition')
    need(len(trades)==counters['bought']==sold+int(not resolved))
    need(sum(blocks.values())==len(decisions) and blocks['selected']==sizes['62']['tested'])
    for q in sizes.values():
        need(q['tested']==q['blocked']+q['passed'] and q['passed']==q['bought']+q['missing_fill'])
    need(sizes['42']['tested']<=sizes['62']['blocked'])
    need(policy=='fallback' or not sizes['42']['tested'])
    return dict(status='resolved' if resolved else 'unresolved',cash=cash,closing=cash if resolved else None,
                net=cash-opening if resolved else None,fees=total_f,deposits=total_d,principal=total_p,
                sales=total_g,enough_sales=sold>=100,decisions=blocks,sizes=sizes,trades=trades,
                **counters,**events(trades,first_attempt,fee)),decisions

def compare_pair(fixed,adaptive,regular_trace,adaptive_trace):
    start=adaptive['first_42']
    need(len(regular_trace)==len(adaptive_trace))
    count=0
    for left,right in zip(regular_trace,adaptive_trace,strict=True):
        if start is not None and left[0]>start:break
        need(left==right,'prior selection or state differs')
        count+=1
    n=next((i for i,t in enumerate(adaptive['trades'])if t['ticket']==42),len(adaptive['trades']))
    need(fixed['trades'][:n]==adaptive['trades'][:n],'prior trades differ')
    if start is None:
        need(fixed['trades']==adaptive['trades'] and fixed['net']==adaptive['net'])
    else:
        need(adaptive_trace[count-1][0]==start and adaptive_trace[count-1][-1]==('ten_percent',))
        need(adaptive['trades'][n]['entry']==start+m.HOUR)
    resolved=all(x['status']=='resolved' for x in (fixed,adaptive))
    change=adaptive['closing']-fixed['closing'] if resolved else None
    post=adaptive['trades'][n:]
    done=[t for t in post if t['net'] is not None]
    post_62=[t for t in done if t['ticket']==62]
    post_42=[t for t in done if t['ticket']==42]
    fixed_later=fixed['trades'][n:]
    if resolved:
        need(change==sum(t['net']for t in done)-sum(t['net']for t in fixed_later),'after-change accounting')
    return dict(shared_decisions_including_trigger=count,shared_trades=n,delta_terminal=change,
                improves=(change>0 if resolved else None),profitable=(adaptive['net']>0 if resolved else None),
                restored=adaptive['after_cross'] is not None,
                sales_change=adaptive['sold']-fixed['sold'],later_fixed_sales=sum(t['gross']is not None for t in fixed_later),
                from_first_small_sales=len(done),from_first_small_42=len(post_42),from_first_small_62=len(post_62),
                priced_42_net=sum(t['net']for t in post_42),priced_later_62_net=sum(t['net']for t in post_62),
                pending=len(post)-len(done),enough_sales=adaptive['enough_sales'])

