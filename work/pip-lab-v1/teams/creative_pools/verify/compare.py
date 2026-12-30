"""Compare the two sealed offline reconstructions. No sample records in the output."""
import json
import sys
from pathlib import Path
from fractions import Fraction as F
from math import ceil
from collections import Counter

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
sys.path.insert(0,str(HERE))
from independent import fixed, digest, LAB, BALANCE, PRINCIPAL, CAP
from supplement import baseline


def read(path):
    return json.loads(path.read_bytes())


counts = Counter()
errors = Counter()


def same(area,left,right):
    counts[area]+=1
    if left!=right:
        if isinstance(left,dict) and isinstance(right,dict):
            for key in left.keys() | right.keys():
                if left.get(key)!=right.get(key) or key not in left or key not in right:
                    errors[area+'/'+key]+=1
        else:
            errors[area]+=1


def result_fields(slot,more):
    fee = slot['basis']-slot['locked']-PRINCIPAL
    known = {'sold':'sold','missing_check':'unresolved_check','missing_sale':'unresolved_sale'}
    action = {'calendar':'deadline','gain':'profit','stop':'stop',None:'absent'}
    columns = dict(bridge=more['bridge'],buy_fee=fee,change=slot.get('after'),due=slot['deadline'],
                   gaps=({'absent':slot['gaps']} if slot['gaps'] else {}),
                   paid=slot['basis'],rank=slot['rank'],reason=action[slot['trigger']],
                   recovered=slot.get('received'),reserved=slot['basis']+fee,signal=slot['request'],
                   status=known[slot['outcome']],target=more['target'])
    if slot['outcome']!='missing_check':
        columns['signal_change']=more['signal_change']
    if slot['outcome']=='sold':
        columns['sale_fee']=slot['exit_fee']
    else:
        columns['missing_at']=more['missing_at']
        if slot['outcome']=='missing_sale':
            columns['failed_sale']=slot['reason']
    return columns


def portfolio(row,passive):
    closed = row['open']==0
    fees = row['paid']-row['locked']-PRINCIPAL*row['purchases']
    data = dict(before_deposits=row['economic_closed'] if closed else None,buy_fees=fees,cash=row['cash'],
                change=row['closed_change'] if closed else None,closed=row['sold'],complete=closed,
                declined=3-row['purchases'],entries=row['purchases'],gap_checks=sum(r['gaps'] for r in row['slots']),
                locked=row['locked'],net_closed=row['closed_change'],open_debit=row['open_debits'],paid=row['paid'],
                passive_sol=row['purchases']*passive,recovered=row['received'],reserve=row['paid']+fees,
                sale_fees=sum(r.get('exit_fee',0) for r in row['slots']),same_three_passive=3*passive,
                terminal=row['terminal'],unresolved=row['open'],wins=sum(r.get('after',0)>0 for r in row['slots']))
    return data


def start_conditions(report, our):
    lo,other,nominal = our['admission']
    required = int(nominal['required_exact'])
    provisional = required-PRINCIPAL
    by_setup = nominal['stop_possible']
    translate = {'reuse':'reuse','target_165':'target','target_165_and_bridge':'both',
                 'target_170':'extended','target_170_and_bridge':'extended_both'}
    appropriate = {key:by_setup[val] for key,val in translate.items()}
    same('admission',report['admission'],dict(allowance=CAP,minimum_fits=lo['fit'],
         minimum_immediate_receipt=nominal['reverse'],minimum_required=int(lo['required_exact']),
         principals=3*PRINCIPAL,profile_required=int(other['required_exact']),provisional=provisional,
         room=CAP-provisional,stop_possible=appropriate,ticket_fits=nominal['fit'],ticket_required=required))
    assert not lo['fit']
    same('admission_cash',[report[k] for k in ['admitted','unchanged_cash','qualified']],[0,BALANCE,False])
    a = our['counts']
    quality = Counter()
    for r in a['quality']:
        quality.update(r)
    quality['usable']=quality.pop('valid')
    context = dict(all_five=a['eligible'],chosen=a['selected'],eligible_events=our['filters']['kept'],
                   old_rank=a['prior_leader_rank'],quality=dict(quality),visible=a['preselection'])
    same('context',{k:report['context'][k] for k in context},context)


def dated(obj,our,extra):
    worth = F(int(our['admission'][-1]['required_exact'])-PRINCIPAL,5_050_000)
    charge = ceil(worth*50_000)
    first = [row for row in extra['signals'] if row['setup']=='new' and row['cut']==75
             and row['policy']=='clock' and row['coverage']=='strict']
    assert len(first)==3 and first[0]['bridge']>0 and not any(x['bridge'] for x in first[1:])
    assert all(row['target']==ceil(worth*298*2575) for row in first)
    for date in obj['dated']:
        rate = date['rate']
        assert rate in (5080,2575)
        annual = ceil(worth*293*rate)
        target = ceil(worth*298*rate)
        target_reserve = PRINCIPAL+target+2*charge
        available = False
        trial = []
        for i in (1,2,3):
            reserved = target_reserve+(0 if available else annual)
            trial.append(dict(rank=i,target=target,bridge_if_new=annual,bridge_needed=not available,
                              reserve=reserved,target_only_reserve=target_reserve,estimate_fits=reserved<=CAP))
            available |= reserved<=CAP
        same('dated',date,dict(rate=rate,attempts=trial,provisional_admitted=0,
                               hypothetical_fits=sum(r['estimate_fits'] for r in trial)))


def compare_sample(label,addition):
    lead = read(LEAD/(label+'.json'))
    assert lead['sample']==label and lead['seal']==digest(LEAD/'Seal.json')
    our = read(HERE/(label+'.json'))['data']
    extra = read(HERE/('Extras-'+label+'.json'))
    reverse = read(HERE/('Reverse-'+label+'.json'))
    assert extra['seal']==reverse['seal']==digest(HERE/'SupplementSeal.json')
    start_conditions(lead,our)
    portfolios = {(r['setup'],r['cut'],r['coverage'],r['policy']):r for r in our['portfolios']}
    pairs = {(r['setup'],r['cut'],r['coverage']):r for r in our['pairs']}
    details = {(r['setup'],r['cut'],r['coverage'],r['policy'],r['rank']):r for r in extra['signals']}
    window_counts = {r['cut']:r['summary'] for r in extra['coverage']}
    visited = set()
    for run in lead['conditional']:
        setup,cut = run['setup'],run['haircut_bps']
        same('lot_coverage',run['lot_coverage'],window_counts[cut])
        for variant in run['cases']:
            code = setup,cut,variant['cover']
            for policy in ('clock','separate'):
                k = code+(policy,)
                assert k not in visited
                visited.add(k)
                saved = portfolios[k]
                same('ledger',variant[policy]['ledger'],portfolio(saved,our['passive_per_ticket']))
                expected = [result_fields(slot,details[k+(slot['rank'],)]) for slot in saved['slots']]
                for actual,planned in zip(variant[policy]['rows'],expected,strict=True):
                    same('slot',actual,planned)
            edge = pairs[code]
            x,y = [portfolios[code+(policy,)]['slots'] for policy in ['clock','separate']]
            shared = [j['after']-i['after'] for i,j in zip(x,y) if 'after' in i and 'after' in j]
            same('paired',variant['advantage'],dict(known_advantage=sum(shared),matched=len(shared),
                    total_advantage=edge['difference'],without_best=edge['without_best']))
    assert visited==set(portfolios)
    holds = {(r['cut'],r['rank']):r for r in reverse['rows']}
    assert len(holds)==len(addition['immediate'])==6
    for item in addition['immediate']:
        cut,rank = item['haircut_bps'],item['rank']
        ref = holds.pop((cut,rank))
        new,free = [portfolios[setup,cut,'strict','separate']['slots'][rank-1] for setup in ('new','reuse')]
        fees = 2*(free['basis']-PRINCIPAL)
        threshold = 589_000+fees
        rounded = 589_000+200*ceil(F(fees,200))
        comparison = dict(haircut_bps=cut,rank=rank,minimum=threshold,rounded_screen=rounded,
                          delayed_december=new['after'],delayed_reuse=free['after'])
        for treatment,source in [('post_buy','post_purchase'),('unchanged','unchanged')]:
            origin = ref[source]
            value = origin['net_after_network']
            comparison[treatment] = dict(receipt=value+fees,state='priced',meets_floor=origin['passed'],
                                         meets_rounded=value+fees>=rounded,reuse_change=value-PRINCIPAL,
                                         december_change=value-PRINCIPAL-new['locked'])
        same('immediate',item,comparison)
    assert not holds
    for cohort in addition['cohorts']:
        record = portfolios[cohort['setup'],cohort['cut'],'strict',cohort['rule']]
        net = None if record['open'] else record['closed_change']
        same('cohort_unique',cohort['unique'],dict(starts=3,closed=record['sold'],net=net))
        same('cohort_shared',cohort['shared'],dict(starts=0,closed=0,net=None))
    dated(addition,our,extra)


def run():
    assert baseline()==read(HERE/'SupplementSeal.json')['check']
    membership = read(HERE/'Overlap.json')
    assert membership['source']==digest(HERE/'identity_check.py') and membership['original']==digest(HERE/'After.json')
    for name,h in read(LEAD/'Seal.json')['manifest']['files'].items():
        assert h==digest(LEAD/name)
    for name,h in read(LEAD/'Seal.json')['manifest']['verified'].items():
        assert h==digest(LAB/name)
    later = read(LEAD/'Supplement.json')
    assert later['seal']==digest(LEAD/'Supplement_seal.json')
    assert read(LEAD/'Supplement_seal.json')['manifest']['code']==digest(LEAD/'supplement.py')
    for name,h in read(LEAD/'Supplement_seal.json')['manifest']['frozen'].items():
        assert h==digest(LEAD/name)
    counts_only = membership['aggregate']
    for kind in ['pools','assets']:
        same('membership',later['results']['overlap'][kind],
             dict(common=counts_only['shared_'+kind],unique=counts_only['distinct_'+kind]))
        assert counts_only['shared_'+kind]==0
    for label in ['opening','late']:
        compare_sample(label,later['results'][label])
    receipt = dict(errors=dict(errors),groups=dict(counts),method=digest(HERE/'compare.py'),
                   lead={k:digest(LEAD/k) for k in ['opening.json','late.json','Supplement.json']},
                   independent={k:digest(HERE/k) for k in ['After.json','Overlap.json','Reverse-opening.json',
                                                           'Reverse-late.json','Extras-opening.json','Extras-late.json']})
    print(dict(counts),dict(errors))
    if errors:
        raise SystemExit(1)
    fixed('Comparison.json',receipt)


if __name__=='__main__':
    run()
