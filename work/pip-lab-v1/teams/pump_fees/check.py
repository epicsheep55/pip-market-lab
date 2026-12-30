"""Bounded, offline mechanical checks on verified projected fields only."""
import sys
from pathlib import Path

OUT=Path(__file__).resolve().parent
SRC=OUT.parents[1]/'pump_sample'
if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.version_info[:2]==(3,12)):
    raise RuntimeError('Use Python 3.12 -I -B -S')


def offline(event,args):
    if event in ('socket.getaddrinfo','socket.connect','socket.bind','socket.sendto'):
        raise RuntimeError('offline calculation')


sys.addaudithook(offline)
sys.path.insert(0,str(SRC))
from events import *
import json
from datetime import datetime,UTC
from collections import defaultdict
import hashlib

NAMES=('lp','protocol','creator','cashback')
B=10000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal(file,payload,create):
    destination=OUT/file
    if create and not destination.exists():
        with destination.open('x',encoding='ascii',newline='\n') as f:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),sealed=payload),f,
                      sort_keys=True,indent=2,allow_nan=False)
            f.write('\n')
    ck(json.loads(destination.read_bytes())['sealed']==payload,'evidence changed')
    return digest(destination)


def pins(create=False):
    ref=SRC/'Measured.json'
    ck(HERE==SRC and digest(ref)=='ff4cf7905e1216858f4b388d5faece8eac4f7ffdfc02b2c1969f4d22ff157522')
    originals=json.loads(ref.read_bytes())
    ck(digest(SRC/'events.py')==originals['code']['events.py'])
    ck(digest(CACHE/'README.md')=='390106b04a3b9abb718a8fc20fd881d4f569e0ef7c553c34d8c92025fd9d9a41')
    return seal('Design.json',dict(design=digest(OUT/'Plan.md'),script=digest(OUT/'check.py'),
                baseline=digest(ref),feed=digest(SRC/'events.py'),schema=digest(CACHE/'README.md'),
                data=DATA,projection=PIN,source_plan=PLAN,period=[START,STOP]),create)


def charges(quote,rates):
    return tuple((quote*b+B-1)//B for b in rates)


def base_interval(rates,fees):
    """Intersect the closed integer intervals producing these ceiling amounts."""
    left,right=0,None
    for b,f in zip(rates,fees):
        if not b:
            if f: return None
            continue
        left=max(left,(f-1)*B//b+1)
        high=f*B//b
        right=high if right is None else min(right,high)
    return None if right is not None and left>right else (left,right)


def rate_possible(gross,fee):
    if gross==0:
        return fee==0
    return max(0,(fee-1)*B//gross+1)<=fee*B//gross


def exact_in(spend,rates):
    provisional=spend*B//(B+sum(rates))
    component=charges(provisional,rates)
    excess=max(0,provisional+sum(component)-spend)
    return provisional,component,provisional-excess


def classify(t,d):
    if t.side=='sell':
        ck(d.instruction=='sell','unexpected sale')
        return 'sale'
    ck(t.side=='buy','unexpected side')
    if d.instruction in ('buy','buy_v2'):
        return 'exact_out'
    ck(d.instruction in ('buy_exact_quote_in','buy_exact_quote_in_v2','multi_hop_swap'),'instruction')
    return 'exact_in'


def count_delta(c,delta):
    c['off']+=int(delta!=0)
    c['observed_higher']+=int(delta>0)
    c['observed_lower']+=int(delta<0)
    c['sum_signed']+=delta
    c['sum_abs']+=abs(delta)
    c['max_abs']=max(c['max_abs'],abs(delta))


def timing(out,current,previous,gross,fees):
    out['rows']+=1
    if previous is None:
        out['unavailable']+=1
        return
    out['available']+=1
    out['rate_vector_changed']+=int(current!=previous)
    out['rate_total_changed']+=int(sum(current)!=sum(previous))
    estimated=charges(gross,previous)
    out['amount_vector_differs_on_actual_gross']+=int(estimated!=fees)
    count_delta(out,sum(fees)-sum(estimated))


def portion(counts,label,n):
    counts[label+'/'+str(n)]+=1


def main():
    pin=pins()
    reference=json.loads((SRC/'Measured.json').read_bytes())
    coverage=Counter()
    filtered=Counter()
    totals=defaultdict(Counter)
    components=defaultdict(Counter)
    timeline=defaultdict(Counter)
    cross=defaultdict(Counter)
    distributions=defaultdict(Counter)
    combinations=defaultdict(Counter)
    matched=Counter()
    network=Counter()
    last={}
    before={}
    touched={}
    txid=None
    for t,d in feed(coverage):
        why=canon(t,d)
        filtered[why]+=1
        if why!='kept':
            continue
        this_tx=(t.slot,t.idx)
        if txid!=this_tx:
            before.update(touched)
            touched.clear()
            txid=this_tx
            current_network=t.fee_lamports,t.tip_lamports
            network['transactions_with_kept_leg']+=1
            network['transaction_charges_once']+=t.fee_lamports
            network['transaction_tips_once']+=t.tip_lamports
        ck(current_network==(t.fee_lamports,t.tip_lamports),'transaction level fields')
        network['if_charges_summed_by_leg']+=t.fee_lamports
        network['if_tips_summed_by_leg']+=t.tip_lamports
        kind=classify(t,d)
        gross=d.user_quote_amount if kind=='exact_in' else d.quote_amount_exact
        rates=(d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps)
        actual=(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
        ck(all(type(v) is int and v>=0 for v in (gross,)+rates+actual),'numeric fields')
        computed=charges(gross,rates)
        delta=tuple(v-w for v,w in zip(actual,computed))
        off=actual!=computed
        bias=sum(delta)
        c=totals[kind]
        c['rows']+=1
        c['gross']+=gross
        c['fees']+=sum(actual)
        c['sum_rates_zero']+=int(not sum(rates))
        c['gross_zero']+=int(not gross)
        c['components_differ']+=off
        c['cancelled_differences']+=int(off and bias==0)
        c['sum_abs_by_component']+=sum(map(abs,delta))
        c['any_rate_impossible']+=int(any(err and not rate_possible(gross,f) for err,f in zip(delta,actual)))
        c['one_ceiling_total_differs']+=int((gross*sum(rates)+B-1)//B!=sum(actual))
        c['one_ceiling_total_bias']+=sum(actual)-(gross*sum(rates)+B-1)//B
        count_delta(c,bias)
        for name,rate,fee,err in zip(NAMES,rates,actual,delta):
            m=components[kind+'/'+name]
            m['rows']+=1
            m['actual_total']+=fee
            m['rate_zero']+=int(rate==0)
            m['fee_zero']+=int(fee==0)
            m['integer_rate_impossible']+=int(err!=0 and not rate_possible(gross,fee))
            count_delta(m,err)
        for segment in (kind+'/block_'+str((t.ts-START)//900),kind+'/instruction_'+d.instruction,
                        kind+'/multi_hop_'+str(int(t.multi_hop))):
            cross[segment]['rows']+=1
            cross[segment]['mismatch']+=off
            cross[segment]['abs_fee_gap']+=abs(bias)
        if off:
            combinations[kind]['/'.join(n for n,e in zip(NAMES,delta) if e)]+=1
            bounds=base_interval(rates,actual)
            c['incompatible_with_any_base']+=int(bounds is None)
            if bounds is not None:
                lo,hi=bounds
                move=lo-gross if lo>gross else hi-gross
                c['base_higher']+=int(move>0)
                c['base_lower']+=int(move<0)
                c['max_minimal_base_shift']=max(c['max_minimal_base_shift'],abs(move))
            distributions[kind]['net_delta/'+str(bias)]+=1
            for n,e in zip(NAMES,delta):
                if e:
                    portion(distributions[kind],n,e)
        # Every variable here is event-local, never from a later pool update.
        if kind=='exact_in':
            spend=d.quote_amount_exact
            provisional,estimated,adjusted=exact_in(spend,rates)
            remainder=spend-gross-sum(actual)
            portion(distributions[kind],'spend_residual',remainder)
            portion(distributions[kind],'provisional_less_actual',provisional-gross)
            c['spend_residual']+=int(remainder!=0)
            c['lp_subtotal_mismatch']+=int(gross+d.lp_fee!=d.quote_with_lp_fee)
            c['provisional_vector_mismatch']+=int(actual!=estimated)
            c['adjusted_gross_mismatch']+=int(gross!=adjusted)
            c['joint_mismatch']+=int(actual!=estimated or gross!=adjusted)
            c['provisional_explains_original']+=int(off and actual==estimated and gross==adjusted)
            c['provisional_new_mismatch']+=int(not off and (actual!=estimated or gross!=adjusted))
            c['spend_residual_and_off']+=int(remainder!=0 and off)
            c['gross_reduced']+=int(adjusted<provisional)
            for segment in (kind+'/block_'+str((t.ts-START)//900),kind+'/instruction_'+d.instruction):
                cross[segment]['provisional_joint_mismatch']+=int(actual!=estimated or gross!=adjusted)
                cross[segment]['spend_residual']+=int(remainder!=0)
            for name,fee,pred in zip(NAMES,actual,estimated):
                components[kind+'/'+name]['provisional_mismatch']+=int(fee!=pred)
            result=actual==estimated and gross==adjusted and remainder==0
        else:
            sign=1 if kind=='exact_out' else -1
            c['lp_subtotal_mismatch']+=int(gross+sign*d.lp_fee!=d.quote_with_lp_fee)
            c['reported_quote_mismatch']+=int(gross+sign*sum(actual)!=d.user_quote_amount)
            denominator=d.r1_exact-sign*d.token_amount_exact
            ck(denominator>0)
            numerator=(d.r2_exact+d.r3_exact)*d.token_amount_exact
            from_reserves=(numerator+(denominator-1 if sign==1 else 0))//denominator
            c['gross_formula_mismatch']+=int(gross!=from_reserves)
            result=not off
        c['strict_formula_and_cash_match']+=int(result)
        timing(timeline[kind+'/prior_transaction'],rates,before.get(t.pool),gross,actual)
        timing(timeline[kind+'/prior_leg'],rates,last.get(t.pool),gross,actual)
        if t.pool in touched:
            timing(timeline[kind+'/within_transaction'],rates,touched[t.pool],gross,actual)
        touched[t.pool]=last[t.pool]=rates

    ck(dict(filtered)==reference['counts']['filters'],'prior universe')
    ck(dict(coverage)==reference['coverage'],'prior coverage')
    for kind,n in reference['counts']['by_instruction'].items():
        now=totals[kind]
        matched[kind+'_rows']=now['rows']
        for name in ('rows','fees','gross'):
            ck(n[name]==now[name],'baseline '+name)
    ck(pins()==pin,'input drift')
    report=dict(design=pin,coverage=coverage,filters=filtered,totals=totals,per_component=components,
                mismatch_combinations=combinations,instruction_and_time=cross,distributions=distributions,
                rate_timing=timeline,network=network,prior_totals_checked=matched)
    print(seal('Arithmetic.json',report,True))
    print(json.dumps(totals,indent=2))


if __name__=='__main__':
    if sys.argv[1:]==['freeze']:
        print(pins(True))
    elif not sys.argv[1:]:
        main()
    else:
        raise ValueError('unexpected argument')
