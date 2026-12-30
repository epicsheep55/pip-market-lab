"""Post-seal translation into the operator's field names, with no imports from pump_trial."""
from collections import Counter
from copy import deepcopy
import json
import sys
from lock import HERE,LAB,seal,check,keep,sha
from math64 import INTERVALS,ORDERS,Assumptions,trade,fund,validate
from rebuild import identify,eligible,basis,activity,scenario,peak_bytes
from verify_marks import verify


def whole_slice(stream,wrapped,counts):
    for t,d in stream:
        if eligible(t,d,wrapped):
            why = validate(t,d)
            if why=='total':
                check(t.side=='buy' and d.instruction.startswith('buy_exact_quote_in') and
                      d.quote_amount_exact-d.user_quote_amount-sum((d.lp_fee,d.protocol_fee,
                      d.creator_fee,d.cashback))==1,'unexplained payment')
                why='remainder'
            counts[{'':'none','component':'formula','nonpositive':'zero','routed':'multi',
                    'remainder':'remainder'}[why]] += 1
        yield t,d


def status(reason):
    if reason in ('acquired','priced','usable'):
        return 'priced'
    if reason=='no_reference':
        return 'absent'
    if reason in ('token_gap','quote_gap'):
        return 'reserve_change'
    if reason.startswith(('current_','prior_')):
        return 'event_exception'
    if reason=='no_prior':
        return 'no_predecessor'
    return reason


def setup_summary(predictions,top,counts):
    return dict(choices=len(predictions),
                lead=dict(slots=top.slots,transactions=top.landed,modern=top.flag),
                pre_slots=sum(x.slots for x in predictions),
                lead_slots_ties=sum(m.slots==top.slots for m in predictions),
                modern=sum(m.flag for m in predictions),all_labels=dict(counts),
                quotes={k:dict(Counter(status(getattr(m,k).reason) for m in predictions))
                        for k in ('buy','sell')})


def convert(params,rows,mode):
    """Independently format the reconstructed outcomes and denominators."""
    passive = params.passive()['net']
    account = []
    for flag,chosen,t in rows:
        fees = params.charges(mode,flag)
        y = fund(params,t,fees)
        path = {'priced':'priced','unavailable':'unavailable','blocked':'capacity','unsold':'unpriced'}[y['outcome']]
        data = dict(budget=y['budget_fits'],reserve=y['budget'],locked=y['deposit'],
                    fees=y['network_in']+y['network_out'],passive=passive,result=path,
                    opening=status(t['reason'].removeprefix('entry_')) if path=='unavailable' else 'priced')
        if path!='unavailable':
            data['quantity']=t['lot']
        if path in ('priced','unpriced'):
            data['closing']=status(t['reason'].removeprefix('exit_'))
            if path=='priced':
                data.update(returned=t['received'],economic=y['economic'],spendable=y['spendable'],
                            zero_economic=y['economic'],zero_spendable=y['spendable'])
            else:
                data.update(zero_economic=y['loss_before_setup'],zero_spendable=y['loss_spendable'])
        if chosen:
            choice = data
        account.append(data)
    finished = [v for v in account if v['result']=='priced']
    admitted = [v for v in account if 'closing' in v]
    def distribution(key):
        items = [q[key] for q in finished]
        return dict(total=sum(items) if items else None,gains=sum(q>0 for q in items),
                    flat=items.count(0),losses=sum(q<0 for q in items),
                    best=max(items,default=None),worst=min(items,default=None),
                    above_passive=sum(q>passive for q in items))
    levels = Counter(q['result'] for q in account)
    summary = dict(opportunities=len(rows),outcomes={k:levels[k] for k in ('unavailable','capacity','unpriced','priced')},
                   budget_fits=sum(q['budget'] for q in account),
                   purchases=dict(Counter(q['opening'] for q in account)),
                   sales=dict(Counter(q['closing'] for q in admitted)),
                   economic=distribution('economic'),spendable=distribution('spendable'),
                   zero_spendable=sum(q['zero_spendable'] for q in admitted) if admitted else None,
                   zero_economic=sum(q['zero_economic'] for q in admitted) if admitted else None,
                   network=sum(q['fees'] for q in finished) if finished else None,
                   held=sum(q['locked'] for q in finished) if finished else None,
                   passive=passive*len(finished) if finished else None)
    return dict(input=params.ticket,case={0:'reference',75:'standard',150:'stress'}[params.bps],
                accounts=('reuse','target','target_bridge')[mode],single=choice,coverage=summary)


def compare(x,y,where='root'):
    check(type(x)==type(y), 'field type '+where)
    if isinstance(x,dict):
        check(x.keys()==y.keys(), 'field names '+where)
        return sum(compare(x[k],y[k],where+'.'+k) for k in x)
    if isinstance(x,list):
        check(len(x)==len(y),'rows '+where)
        return sum(compare(l,r,where+'['+str(i)+']') for i,(l,r) in enumerate(zip(x,y)))
    check(x==y,'field mismatch '+where)
    return 1


def run():
    sealed = seal()
    original = HERE/'reconstruction.json'
    snapshot = json.loads(original.read_bytes())['details']
    check(snapshot['seal']==sealed and sha(original)=='410065fff7d45746221328d77b85a35e18671450c053e8aecffc27f38aa025a9',
          'first independent receipt')
    check(all(sha(HERE/(k+'.csv'))==v for k,v in snapshot['tables'].items()),'independent tables')
    marks = keep(HERE/'marks_check.json',verify())
    parent = LAB/'pump_trial'
    design = json.loads((parent/'Design.json').read_bytes())
    for name,value in design['sources'].items():
        check(sha(parent/name)==value,'operator source '+name)
    for name,value in design['frozen_inputs'].items():
        check(sha(LAB/'pump_sample'/name)==value,'frozen input '+name)
    check(sha(parent/'Marks.json')==design['usd'],'conversion mark hash')
    def offline(event,args):
        if event in ('socket.connect','urllib.Request','socket.getaddrinfo'):
            raise PermissionError('offline only')
    sys.addaudithook(offline)
    sys.path.insert(0,str((LAB/'pump_sample').resolve()))
    from events import feed,SOL
    totals,labels = Counter(),Counter()
    candidates,top,n = identify(whole_slice(feed(totals),SOL,labels),SOL)
    check(dict(totals)==snapshot['joined'] and n==snapshot['migration_events'],'feed')
    first = json.loads(json.dumps(activity(candidates,top)))
    compare(first,snapshot['preselection'])
    summary = setup_summary(candidates,top,labels)
    params = [Assumptions(unit,bps,network,*basis()) for unit in ORDERS for bps,network in INTERVALS]
    outcomes = []
    for cfg,initial in zip(params,snapshot['scenarios'],strict=True):
        repeat = json.loads(json.dumps(scenario(cfg,candidates,top)))
        compare(initial,repeat,'independent reproduction')
        rows = [(m.flag,m is top,trade(cfg,m.buy,m.sell)) for m in candidates]
        outcomes.extend(convert(cfg,rows,k) for k in range(3))
    source = LAB/'pump_sample'/'Reviewed.json'
    check(json.loads(source.read_bytes())['subsets']==dict(labels),'all labels')
    rebuilt = dict(seal=sha(parent/'Design.json'),results=dict(archive=sha(source),
                   marks=sha(parent/'Marks.json'),summary=summary,scenarios=outcomes))
    saved = json.loads((parent/'Replay.json').read_bytes())
    count = compare(rebuilt,saved)
    mutation = []
    for name,branch,key in [('one_unit','single','quantity'),('one_micro','single','returned'),
                            ('held_cash','coverage','held'),('unknown_loss','coverage','zero_economic')]:
        changed = deepcopy(saved)
        changed['results']['scenarios'][0][branch][key]+=1
        try:
            compare(rebuilt,changed)
        except ValueError:
            mutation.append(name)
    check(len(mutation)==4,'mutation')
    peak = peak_bytes()
    check(peak<650000000,'comparison memory')
    check(seal()==sealed,'source changed')
    proof = dict(independent_seal=sealed,independent_result=sha(original),driver=sha(HERE/'replay_check.py'),
                 operator_result=sha(parent/'Replay.json'),operator_seal=rebuilt['seal'],verified_marks=marks,
                 matched_fields=count,leader_rows=len(outcomes),coverage_rows=len(outcomes),
                 leader_fields=sum(compare(q['single'],q['single']) for q in outcomes),
                 coverage_fields=sum(compare(q['coverage'],q['coverage']) for q in outcomes),
                 pool_cases=len(candidates)*len(outcomes),summary=summary,
                 rejected_mutations=mutation,matched=True)
    print(keep(HERE/'comparison.json',proof,True),count,'fields, peak bytes',peak)


if __name__=='__main__':
    run()
