"""Independent integer checks. Aggregate output only, with no external access."""
import sys
from pathlib import Path
if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
        and sys.version_info[:2]==(3,12)):
    raise RuntimeError('Use Python 3.12 -I -B -S')
ROOT=Path(__file__).resolve().parent
SAMPLE=ROOT.parents[1]/'pump_sample'


def offline(event,args):
    if event in ('socket.getaddrinfo','socket.connect','socket.bind','socket.sendto'):
        raise RuntimeError('offline only')


sys.addaudithook(offline)
sys.path.insert(0,str(SAMPLE))
from events import *
from collections import defaultdict
from datetime import datetime,UTC
import json


def bind(name,body,allow):
    path=ROOT/name
    if allow and not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as f:
            json.dump({'utc':datetime.now(UTC).isoformat(),'sealed':body},f,sort_keys=True,indent=2)
            f.write('\n')
    ck(json.loads(path.read_bytes())['sealed']==body)
    return sha(path.read_bytes())


def verify_design(create):
    fingerprint={n:sha((ROOT/n).read_bytes()) for n in
                 ('Design.json','Arithmetic.json','Challenge.md','challenge.py')}
    ck(fingerprint['Arithmetic.json']=='6b70ae665d73d6436a2064b974d834478b3104d73d4c7c3010db62305021e7a9')
    prior=json.loads((ROOT/'Design.json').read_bytes())['sealed']
    ck(sha((SAMPLE/'events.py').read_bytes())==prior['feed'])
    ck(sha((CACHE/'README.md').read_bytes())==prior['schema'])
    return bind('Second.json',fingerprint,create)


def component(q,b):
    floor,frac=divmod(q*b,10_000)
    return floor+int(bool(frac))


def prediction(quoted,rates,inclusive):
    q=divmod(quoted*10_000,10_000+sum(rates))[0] if inclusive else quoted
    paid=tuple(component(q,b) for b in rates)
    g=min(q,quoted-sum(paid)) if inclusive else q
    return q,paid,g


class Lag:
    def __init__(self):
        self.period=None
        self.latest={}
        self.waiting={}

    def previous(self,period,market,vector):
        if self.period!=period:
            ck(self.period is None or self.period<period)
            self.latest.update(self.waiting)
            self.waiting.clear()
            self.period=period
        self.waiting[market]=vector
        return self.latest.get(market)


def challenge():
    pin=verify_design(False)
    expected=json.loads((ROOT/'Arithmetic.json').read_bytes())['sealed']
    filters,coverage=Counter(),Counter()
    actual=defaultdict(Counter)
    timing=defaultdict(Counter)
    clocks={k:Lag() for k in ('transaction','slot','timestamp')}
    pools=defaultdict(set)
    original=Counter()
    rule=Counter()
    flag=Counter()
    overlap=Counter()
    rates_freq=Counter()
    activity=Counter()
    for t,d in feed(coverage):
        tag=canon(t,d)
        filters[tag]+=1
        if tag!='kept':
            continue
        kind='sale' if d.instruction=='sell' else 'exact_out' if d.instruction in ('buy','buy_v2') else 'exact_in'
        inclusive=kind=='exact_in'
        reported=(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
        bps=(d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps)
        price=d.quote_amount_exact
        gross=d.user_quote_amount if inclusive else price
        q,fees,g=prediction(price,bps,inclusive)
        observed_fees=sum(reported)
        direct=tuple(component(gross,b) for b in bps)
        delta=observed_fees-sum(direct)
        unallocated=price-gross-observed_fees if inclusive else 0
        ck(unallocated in (0,1))
        sign=-1 if kind=='sale' else 1
        ck(d.quote_with_lp_fee==gross+sign*d.lp_fee)
        ck(inclusive or d.user_quote_amount==gross+sign*observed_fees)
        raw_mismatch=direct!=reported
        failed=fees!=reported or g!=gross
        exceptional=bool(gross and d.creator_fee_bps and not d.creator_fee)
        flags=[]
        if failed:flags.append('formula')
        if unallocated:flags.append('remainder')
        if gross==0:flags.append('zero')
        if t.multi_hop:flags.append('multi')
        overlap['+'.join(flags) or 'none']+=1
        original[kind]+=raw_mismatch
        ratecount=sum(bool(b) for b in bps)
        activity[ratecount]+=1
        rates_freq[sum(bps)]+=1
        c=actual[kind]
        c['rows']+=1
        c['nominal_failure']+=failed
        c['user_spend_residual']+=bool(unallocated)
        c['zero_creator_amount_positive_rate_positive_gross']+=exceptional
        c['exception_symmetric_difference']+=failed!=exceptional
        c['creator_and_cashback_positive_rates']+=int(bool(bps[2] and bps[3]))
        c['creator_and_cashback_positive_fees']+=int(bool(reported[2] and reported[3]))
        c['creator_or_cashback_exclusive']+=int(bool(bps[2])!=bool(bps[3]))
        c['paid_creator_total']+=reported[2]
        c['positive_gross']+=int(gross>0)
        c['one_or_more_zero_rate_with_positive_payment']+=int(any(f and not b for f,b in zip(reported,bps)))
        c['no_formula_or_spend_flag']+=int(not failed and not unallocated)
        c['eligible_single_leg_candidate']+=int(not flags)
        c['strict_without_multi_or_zero']+=int(not flags)
        if failed:
            pools['unexplained'].add(t.pool)
            pools[kind+'_unexplained'].add(t.pool)
            c['unexplained_abs_original']+=abs(delta)
            c['unexplained_negative']+=delta<0
            c['unexplained_creator_only']+=sum(a!=b for a,b in zip(reported,direct))==1 and direct[2]!=reported[2]
            c['unexplained_zero_actual_creator']+=reported[2]==0
        if unallocated:
            pools['one_lamport'].add(t.pool)
            c['residual_all_integral']+=int(all((q*b)%10_000==0 for b in bps))
            c['residual_unchanged_quote']+=int(q==g)
        if inclusive and not failed:
            ck(q>=g and q-g<=max(0,ratecount-1))
            ck(0<=unallocated<=sum(bps)//10_000+1)
            c['nominal_spend_adjustments']+=q!=g
            c['largest_spend_adjustment']=max(c['largest_spend_adjustment'],q-g)
            rule[f'decrease_{q-g}_fee_error_{delta}']+=1
        if raw_mismatch and not failed:
            pools['mechanical'].add(t.pool)
            c['explained']+=1
            c['explained_abs']+=abs(delta)
            ck(delta>0)
        for label,period in (('transaction',(t.slot,t.idx)),('slot',t.slot),('timestamp',t.ts)):
            prior=clocks[label].previous(period,t.pool,bps)
            bucket=timing[label+'/'+kind]
            if prior is None:
                bucket['missing']+=1
                continue
            bucket['available']+=1
            bucket['vector_change']+=prior!=bps
            if prior==bps:
                f0,g0=fees,g
            else:
                _,f0,g0=prediction(price,prior,inclusive)
            err=sum(f0)-observed_fees
            bucket['fee_error_rows']+=bool(err)
            bucket['fee_error_abs']+=abs(err)
            bucket['fee_error_max']=max(abs(err),bucket['fee_error_max'])
            bucket['understated_fee']+=err<0
            bucket['overstated_fee']+=err>0
            bucket['gross_error']+=int(gross!=g0)
            bucket['gross_error_abs']+=abs(g0-gross)
            bucket['all_amounts_differ_or_incomplete']+=int(gross!=g0 or f0!=reported or bool(unallocated))
            if not flags:
                bucket['strict_available']+=1
                bucket['strict_changed']+=prior!=bps
                bucket['strict_fee_error_rows']+=bool(err)
                bucket['strict_fee_error_abs']+=abs(err)
                bucket['strict_fee_error_max']=max(abs(err),bucket['strict_fee_error_max'])
    ck(dict(coverage)==expected['coverage'] and dict(filters)==expected['filters'])
    for kind,c in actual.items():
        ck(original[kind]==expected['totals'][kind]['components_differ'])
        ck(c['no_formula_or_spend_flag']==expected['totals'][kind]['strict_formula_and_cash_match'])
        ck(timing['transaction/'+kind]['vector_change']==expected['rate_timing'][kind+'/prior_transaction']['rate_vector_changed'])
    ck(max(rates_freq)<10_000)
    summary=dict(design=pin,original=dict(original),actual=actual,overlap=overlap,
                 pools={n:len(v) for n,v in pools.items()},timing=timing,
                 correction_matrix=rule,active_component_counts={str(k):v for k,v in activity.items()},
                 min_sum_bps=min(rates_freq),max_sum_bps=max(rates_freq))
    ck(verify_design(False)==pin)
    print(bind('Challenge.json',summary,True))
    print(json.dumps({n:v for n,v in summary.items() if n!='timing'},indent=2))


if __name__=='__main__':
    if sys.argv[1:]==['freeze']:
        print(verify_design(True))
    elif len(sys.argv)==1:
        challenge()
