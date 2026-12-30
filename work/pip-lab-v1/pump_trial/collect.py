"""Offline archive bindings. The public keys used for grouping never enter a saved report."""
import sys,json
from pathlib import Path
from collections import Counter,defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent))
import value as m
from marks import HERE,extract,sha,check,enc,save,D
PREV=HERE.parent/'pump_sample'
sys.path.insert(0,str(PREV))
import accounting_v2 as past
import agree_v2
MARKS='01104dedcdd7c58fe979fce64cd136838dca7d44ad5489f7cf6a2c830a821f49'
DATA='37129a311a911a66b49af62650156cf89978afb349c0f8dabd797317046d3d5c'
def interpret(t,d):
    recorded=past.decomposition(t,d)
    tag=recorded['tag']
    rates=(d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps)
    fees=(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
    if tag=='exact_in':
        gross,expected=m.pay(d.quote_amount_exact,rates)
        check(gross==recorded['gross']or expected!=fees,'refinement')
    else:
        gross=recorded['gross']
        expected=m.fraction(gross,rates)
    if expected!=fees or recorded['gross']!=gross:tag='formula'
    elif recorded['off']:tag='remainder'
    elif t.multi_hop:tag='multi'
    elif not gross or not d.token_amount_exact:tag='zero'
    else:tag='none'
    x,y,q=recorded['post']
    before=(d.r1_exact,d.r2_exact+d.r3_exact)
    return dict(tag=tag,prior=before,post=(x,y+q),physical=d.r2_exact,
                rates=rates,tx=(t.slot,t.idx))
def observation(before,now):
    if not before:return 'no_predecessor'
    if now['tx']==before['tx']:return 'same_transaction'
    if now['tag']!='none'or before['tag']!='none':return 'event_exception'
    if now['prior']!=before['post']:return 'reserve_change'
    if now['rates']!=before['rates']:return 'rate_change'
    return m.Snapshot(*now['prior'],now['physical'],before['rates'])
def choose(past_rows,checked_counts):
    counters=Counter();tx=defaultdict(set);slots=defaultdict(set);flags={};last={}
    observations={'buy':{},'sell':{}}
    binding={}
    for t,d in past_rows:
        if past.canon(t,d)!='kept':continue
        k=t.pool
        check((k not in binding or binding[k]==t.mint) and type(t.token_2022)is bool)
        binding[k]=t.mint
        event=interpret(t,d)
        counters[event['tag']]+=1
        if t.ts<1792106400:
            tx[k].add((t.slot,t.idx));slots[k].add(t.slot);flags[k]=t.token_2022
        elif k in slots:
            for name,start in [('buy',m.ENT),('sell',m.OUT)]:
                if start<=t.ts<start+60 and k not in observations[name]:
                    observations[name][k]=observation(last.get(k),event)
        last[k]=event
    check(counters==checked_counts,'fee audit mismatch')
    check(bool(slots))
    order=sorted(slots,key=lambda p:(-len(slots[p]),-len(tx[p]),p))
    def meta(p):
        return dict(slots=len(slots[p]),transactions=len(tx[p]),modern=flags[p])
    universe=[dict(meta(p),buy=observations['buy'].get(p,'absent'),sell=observations['sell'].get(p,'absent'))for p in order]
    diagnostic=dict(choices=len(universe),lead=meta(order[0]),pre_slots=sum(len(z)for z in slots.values()),
         lead_slots_ties=sum(len(v)==len(slots[order[0]])for v in slots.values()),
         all_labels=dict(counters),modern=sum(flags.values()),
         quotes={k:dict(Counter('priced'if isinstance(market[k],m.Snapshot)else market[k]for market in universe))for k in observations})
    return diagnostic,universe
def inputs():
    blob=(HERE/'Marks.json').read_bytes()
    check(sha(blob)==MARKS and enc(extract())==blob,'marks source')
    proofs=(PREV/'Reviewed.json').read_bytes()
    check(sha(proofs)==DATA and agree_v2.match()==json.loads(proofs),'fee evidence')
    checked=json.loads(proofs)
    history=json.loads((PREV/'Measured.json').read_bytes())
    check(all(sha((PREV/p).read_bytes())==d for p,d in history['code'].items()))
    checks=json.loads(blob)['marks']
    prices=[]
    for key,cut in [('buy',m.ENT),('sell',m.OUT)]:
        item=checks[key]
        check(item['end_us']==(cut-5)*1000000-1)
        price=D(item['price'])*1000000
        check(price==int(price)>0)
        prices.append(int(price))
    return checked['subsets'],prices
def run():
    expected,prices=inputs()
    info,choices=choose(past.feed(Counter()),expected)
    cases=[]
    for face in m.PRINCIPAL:
        for case in m.GAS:
            for held in m.ACC:
                tests=[m.session(p,face,case,held,*prices)for p in choices]
                leader=tests[0]
                broad=m.combine(tests)
                check(sum(broad['outcomes'].values())==info['choices'])
                if broad['economic']['total']is not None:
                    check(broad['economic']['total']-broad['held']==broad['spendable']['total'])
                cases.append(dict(input=face,case=case,accounts=held,single=leader,coverage=broad))
    check(len(cases)==18)
    return dict(archive=DATA,marks=MARKS,summary=info,scenarios=cases)
def design():
    inputs()
    return dict(sources={p:sha((HERE/p).read_bytes())for p in ('value.py','test_value.py','marks.py','Plan.md','collect.py')},
         frozen_inputs={p:sha((PREV/p).read_bytes())for p in ('agree_v2.py','accounting_v2.py','access.py','columns.py','events.py','Reviewed.json','Inputs.json','Plan.md')},usd=MARKS)
def main(args):
    check(__debug__ and sys.version_info[:2]==(3,12))
    if args==['design']:
        check(not (HERE/'Replay.json').exists())
        return print(save(HERE/'Design.json',enc(design())))
    check(len(args)==2 and args[0]in ('score','verify'))
    before=enc(design())
    check(before==(HERE/'Design.json').read_bytes()and sha(before)==args[1])
    out=enc(dict(seal=args[1],results=run()))
    check(before==enc(design()))
    f=HERE/'Replay.json'
    if args[0]=='score':print(save(f,out))
    else:
        check(f.read_bytes()==out)
        print('confirmed',sha(out))
    p=json.loads(out)['results']
    print(p['summary'])
    for x in p['scenarios']:
        if x['case']=='standard':
            print(x['input'],x['accounts'],x['single'],x['coverage']['outcomes'],x['coverage']['spendable'])
if __name__=='__main__':main(sys.argv[1:])
