"""PIP-185 independent reconstruction from bound Round 1 material only. Stdlib."""
from collections import Counter, defaultdict
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from struct import Struct
import hashlib
import json
import sys

WORK = Path(__file__).resolve().parent
LAB = WORK.parents[2]
R1 = "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0"
RECEIPT = "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e"
PROPOSAL = "d361ab5ad170ecc5f18b35d5513c713199d5c387c5fabdd2f4d075d51e8e5667"
PLAN = "95e1c3ac877895ea9cc364866cb45fe7f4c54aea73354d24bbeb42a5c41cc399"
SCHEMA = "864bf2277161d573bf9f972db36de9358e58bf666553befeecc00f98847189bc"
REF = {"majors":"BTCUSDT","solana":"SOLUSDC"}
HOURS = (24,12,24,12,48,12,24,24,12,96,24,24)
CAL = {"majors":("2025-08","2026-02","2026-08"),"solana":("2025-12","2026-06","2026-12")}
BUDGET = 8_000_000
def ensure(ok,label):
    if not ok:
        raise ValueError(label)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def bound(path,sha):
    contents = (LAB/path).read_bytes()
    ensure(digest(contents)==sha, 'changed '+str(path))
    return contents

def specifications():
    protocol = json.loads(bound('protocol.json',R1))['data']
    receipt = json.loads(bound('run01/receipt.json',RECEIPT))
    ensure(receipt['plan']==R1 and tuple(protocol['hours'])==HOURS,'R1 mismatch')
    for g in REF:
        ensure(tuple(protocol['periods'][g][1:])==CAL[g],g+' periods')
    bound('teams/agent_crypto/Test.md',PROPOSAL)
    bound('teams/week_reference/Plan.md',PLAN)
    bound('teams/week_reference/Schema.md',SCHEMA)
    bound('Study.md',protocol['spec'])
    for stem in ('sim.py','rules.py'):
        bound('engine/'+stem,protocol['rules'][stem])
    arms={row['worker']:row['sha'] for row in receipt['records']}
    ensure(set(arms)==set(range(1,13)),'arm inventory')
    return protocol,arms

def epoch(month):
    return int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())

def ym(stamp):
    return datetime.fromtimestamp(stamp,UTC).strftime('%Y-%m')

def choose(symbols,vectors,mood):
    """One pass over each observed symbol updates the twelve ranked lists independently."""
    live = [(s,v) for s,v in zip(symbols,vectors,strict=True) if v is not None]
    best = {}
    if len(live)<4:
        return [None]*12
    rising = sum(v[2]>0 for _,v in live)
    for sym,v in sorted(live):
        r1,r6,day,three,week,hi,ratio,flow,noise,strength,_,z,fast,old,_ = v
        trend = day>0 and r6>0
        oversold = strength<.4 and z<-1.75
        leader = sym[:-4] in ('BNB','BTC','ETH','SOL')
        tests = ((trend,day),
                 (r1>0 and week>0 and r6<-.015,-r6),
                 (ratio>1.25 and hi>0,hi),
                 (r6>0 and ratio>=1.2 and flow>.54,flow),
                 (leader and day>=0 and week>0,week),
                 (.005<r6<.10 and ratio>=2,ratio),
                 (.5<strength<.8 and old<=0<fast,fast),
                 (mood is not None and mood<=35 and day<0 and r1>0,-day),
                 (strength<.4 and z<=-1.75,-z),
                 (week>0 and three>0,week+three/2),
                 (trend and 5*rising>=3*len(live) or oversold and 5*rising<=2*len(live),
                  day if 5*rising>=3*len(live) else -z),
                 (flow>.5 and hi>0 and ratio>1.5 and noise<.004,hi/(noise+.0001)))
        for rule,(accept,merit) in enumerate(tests):
            if accept and (rule not in best or merit>best[rule][0]):
                best[rule]=(merit,sym)
    return [best.get(i,(0,None))[1] for i in range(12)]

class Market:
    fields = Struct('<7d')
    def __init__(self, group, bindings):
        self.group=group
        path='inputs/'+group+'.'
        meta=json.loads(bound(path+'json',bindings['json']))
        self.start=meta['start']
        self.n=meta['hours']
        self.syms=tuple(meta['symbols'])
        self.ref=REF[group]
        self.sol=next(s for s in self.syms if s[:-4]=='SOL')
        self.prices=bound(path+'bin',bindings['bin'])
        ensure(len(self.prices)==self.n*7*self.fields.size and self.ref in self.syms,'tape')
        self.signals={}
        features=bound(path+'jsonl',bindings['jsonl'])
        for ix,line in zip(range(168,self.n,6),features.splitlines(),strict=True):
            i,mood,vec=json.loads(line)
            ensure(i==ix and len(vec)==7,'feature alignment')
            self.signals[self.start+3600*i]=choose(self.syms,vec,mood)
    def bar(self,symbol,timestamp):
        i,delay=divmod(timestamp-self.start,3600)
        ensure(not delay and 0<=i<self.n,'outside tape')
        return self.fields.unpack_from(self.prices,(self.n*self.syms.index(symbol)+i)*self.fields.size)

def directions(tape,start,end):
    """Every completed hour from D-168h through D-1h is checked."""
    daily={}
    for day in range(start,end,86400):
        anchor=day-168*3600
        observations=[tape.bar(tape.ref,k) for k in range(anchor,day,3600)]
        first,last=observations[0][0],observations[-1][3]
        status=None if any(min(bar[:4])<=0 for bar in observations) else last>first
        daily[day]=(anchor,first if first>0 else None,day-3600,last if last>0 else None,status)
    return daily

def windows(group):
    a,b,c=map(epoch,CAL[group])
    return (('validation',a,b),('later',b,c))

def allowed(cash,size,fee):
    return (420000<=size<=620000 and size%10000==0 and size+2*fee<=820000 and
            cash>=10*(size+2*fee))

def stake_from(cash):
    return next((n for n in range(620000,419999,-10000) if allowed(cash,n,3100)),0)

def level(order,relative,stress=False):
    factor,fixed = (.995,6200) if stress else (.998,3100)
    return int(order*(factor*factor)*relative)-order-2*fixed

def event_price(tape,symbol,decision,limit):
    start=decision+3600
    finish=start+3600*limit
    base=tape.bar(symbol,start)[0]
    if base<=0:
        return 'no_entry',start,None
    for stamp in range(start,finish+1,3600):
        opening,_,low,*_=tape.bar(symbol,stamp)
        if opening<=0:
            return 'unpriced',stamp,None
        if stamp==finish:
            return 'time',stamp,opening/base
        if low<=base*.85:
            return 'stop',stamp,min(.85,opening/base)
    raise AssertionError('scheduled sale')

def benchmark(tape,start,end):
    p=tape.bar(tape.sol,start+3600)[0]
    q=tape.bar(tape.sol,end-3600)[0]
    return level(620000,q/p) if min(p,q)>0 else None

def anchor(stamp):
    return stamp-stamp%86400

def initial_grid(tape,original,daybook,left,right,rule):
    """Use recorded ticket sizes. A canceled order needs the preceding original cash for sizing."""
    filled={t[0]:t for t in original['trades']}
    ensure(len(filled)==len(original['trades']),'duplicate decision')
    pending=original['unresolved']
    busy_until=left-1
    recorded_cash=BUDGET
    out=[]
    horizon=HOURS[rule-1]
    reviews=Counter()
    for decision in range(left,right,21600):
        reviews['reviews']+=1
        s=tape.signals[decision][rule-1]
        if s is None:
            continue
        reviews['signals']+=1
        if decision<=busy_until:
            reviews['overlap']+=1
            continue
        if decision+3600*(horizon+1)>=right:
            reviews['window_end']+=1
            continue
        keep=daybook[anchor(decision)][-1]
        if decision in filled:
            trade=filled.pop(decision)
            ensure(trade[1]==s and trade[2]==decision+3600,'initial sale identity')
            busy_until=trade[3]
            out.append([decision,s,trade[5],'closed',keep])
            recorded_cash=trade[8]
        elif pending and decision==pending['decision']:
            ensure(pending['asset']==s and pending['entry']==decision+3600,'original interruption')
            out.append([decision,s,pending['size'],'unresolved',keep])
            reviews['unpriced']+=1
            break
        elif tape.bar(s,decision+3600)[0]<=0 and stake_from(recorded_cash)>0:
            out.append([decision,s,stake_from(recorded_cash),'canceled',keep])
            reviews['no_entry']+=1
        else:
            reviews['too_small']+=1
    ensure(not filled,'missing original time')
    for k in ('reviews','signals','overlap','window_end','unpriced','too_small','no_entry'):
        ensure(reviews[k]==original['audit'].get(k,0),'timing '+k)
    ensure(bool(pending)==bool(reviews['unpriced']),'unresolved count')
    return out

def load_once():
    protocol,digests=specifications()
    markets={g:Market(g,protocol['sources'][g]) for g in REF}
    controls={}
    for rule,sha in digests.items():
        source=json.loads(bound(f'run01/arm-{rule:02d}.json',sha))
        ensure(source['plan']==R1 and source['arm']==rule,'binding')
        for g in REF:
            for item in source['books'][g]['outcomes']:
                if item['scenario']=='standard' and item['phase'] in ('validation','later'):
                    key=g,rule,item['phase']
                    ensure(key not in controls and item['id']==rule and item['group']==g,'calendar key')
                    controls[key]=item
    ensure(len(controls)==48,'calendar size')
    return markets,controls

def daily_grids(markets):
    return {(g,phase):directions(tape,start,end)
            for g,tape in markets.items() for phase,start,end in windows(g)}

def survey(markets,controls,decisions):
    pre={}
    for g,tape in markets.items():
        for phase,left,right in windows(g):
            daybook=decisions[g,phase]
            for rule in range(1,13):
                key=g,rule,phase
                slots=initial_grid(tape,controls[key],daybook,left,right,rule)
                pre[key]=slots
    return pre

def baseline(tape,left,right,rule,archive,days):
    """Rebuild from ranked decisions, with first-principles pricing and ticket budgets."""
    settled=peak=BUDGET
    last=left-1
    audit=Counter()
    history=[]
    closed=[]
    draw=friction=0
    horizon=HOURS[rule-1]
    unresolved=None
    for decision in range(left,right,21600):
        audit['reviews']+=1
        asset=tape.signals[decision][rule-1]
        if not asset:
            continue
        audit['signals']+=1
        if decision<=last:
            audit['overlap']+=1
            continue
        if decision+3600*(horizon+1)>=right:
            audit['window_end']+=1
            continue
        principal=stake_from(settled)
        if not principal:
            audit['too_small']+=1
            continue
        kind,stamp,ratio=event_price(tape,asset,decision,horizon)
        audit[kind]+=1
        x=dict(decision=decision,symbol=asset,entry=decision+3600,stamp=stamp,stake=principal,
               reason=kind,keep=days[anchor(decision)][-1],ratio=ratio,net=None,adverse=None)
        history.append(x)
        if kind=='no_entry':
            continue
        if kind=='unpriced':
            unresolved=dict(decision=decision,asset=asset,entry=x['entry'],unknown=stamp,size=principal)
            break
        net=level(principal,ratio)
        x.update(net=net,adverse=level(principal,ratio,True))
        settled+=net
        peak=max(peak,settled)
        draw=max(draw,peak-settled)
        last=stamp
        closed.append([decision,asset,x['entry'],stamp,kind,principal,round(ratio,12),net,settled])
        friction+=int(principal*round(ratio,12))-principal-net
    pnl=[v[7] for v in closed]
    expected=dict(group=tape.group,id=rule,start=ym(left),end=ym(right),scenario='standard',bps=20,fee=3100,
                  n=len(closed),wins=sum(n>0 for n in pnl),flat=pnl.count(0),draw=draw,cost_total=friction,
                  net=None if unresolved else settled-BUDGET,closed_net=sum(pnl),audit=dict(audit),
                  unresolved=unresolved,hold_sol=benchmark(tape,left,right),trades=closed,
                  without_best=sum(pnl)-max(pnl) if len(pnl)>1 else None)
    for field,v in expected.items():
        ensure(archive[field]==v,'baseline mismatch '+field)
    return history

def expected_value(events):
    bins=defaultdict(list)
    for rec in events:
        if rec['net'] is not None:
            bins[ym(rec['decision']),rec['symbol'],rec['stake']].append(rec)
    groups=[]
    total=Fraction()
    mixed=0
    for (month,symbol,principal),members in sorted(bins.items()):
        n=len(members)
        k=sum(r['keep'] is True for r in members)
        net=sum(r['net'] for r in members)
        kept=sum(r['net'] for r in members if r['keep'] is True)
        partial=Fraction(net*k,n)
        total+=partial
        mixed+=0<k<n
        groups.append((month,symbol,principal,n,k,net,kept,partial))
    return total,mixed,groups

def caseid(g,rule,phase):
    return f'{g}|{rule}|{phase}'

def screen(slots,days):
    row={}
    for key,events in slots.items():
        g,rule,phase=key
        counts=Counter(r[3] for r in events)
        retains=Counter(r[3] for r in events if r[4] is True)
        record=dict(scheduled=len(events),events=events,unknown=sum(r[4] is None for r in events),
                    days_missing=sum(r[-1] is None for r in days[g,phase].values()))
        for status in ('closed','canceled','unresolved'):
            record[status]=counts[status]
            record['rise_'+status]=retains[status]
        row[caseid(*key)]=record
    return row

def repriced(events,reference,adverse=False):
    column='adverse' if adverse else 'net'
    fee=6200 if adverse else 3100
    arithmetic=sum(r[column] for r in events if r['keep'] is True and r[column] is not None)
    failure=failed=None
    cash=BUDGET
    ledger=[]
    for event in events:
        d=event['decision']
        keep=event['keep']
        if keep is False:
            continue
        size=event['stake']
        if keep is None:
            failure='history'
        elif not allowed(cash,size,fee):
            failure='budget'
        elif event['reason']=='no_entry':
            continue
        elif event['reason']=='unpriced':
            failure='unresolved'
        if failure:
            failed=d
            break
        amount=event[column]
        cash+=amount
        ledger.append([d,event['symbol'],size,event['stamp'],event['reason'],amount,cash])
    gains=[r[5] for r in ledger]
    best=max(gains,default=None)
    total=sum(gains)
    ensure(BUDGET+total==cash,'ledger accounting')
    refnet=[r[5] for r in ledger if r[1]==reference]
    return dict(net=None if failure else total,reason=failure,failed=failed,sales=len(gains),
                wins=sum(v>0 for v in gains),stops=sum(r[4]=='stop' for r in ledger),
                reference_sales=len(refnet),reference_net=sum(refnet),closed_net=total,best=best,
                without_best=None if failure or best is None else total-max(0,best),
                arithmetic=arithmetic,ledger=ledger)

def describe(report,inventory,phase):
    base=report['standard']
    later=phase=='later'
    net=base['net']
    by_name=Counter()
    for row in base['ledger']:
        by_name[row[1]]+=row[5]
    no_strongest=None if net is None else net-max([0,*by_name.values()])
    expected=Fraction(*report['expected'])
    def beats(x,y=0):
        return None if x is None or y is None else x>y
    checks=dict(original_complete=not(inventory['canceled'] or inventory['unresolved']),
                usable_days=not(inventory['unknown'] or inventory['days_missing']),
                funded_standard=base['reason'] is None,mixed=report['mixed']>0,cash=beats(net),
                unfiltered=beats(net,report['original']),benchmark=beats(net,report['sol']),
                matched=beats(net,expected),without_best=beats(base['without_best']))
    if later:
        checks.update(hundred=base['sales']>=100,stress=beats(report['stress']['net']))
    return dict(checks=checks,pass_period=all(checks.values()),symbol_net=dict(by_name),
                without_strongest_symbol=no_strongest,other_net=base['closed_net']-base['reference_net'],
                other_sales=base['sales']-base['reference_sales'])

def score(markets,controls,days,pre):
    out={}
    details={}
    for g,tape in markets.items():
        for phase,left,right in windows(g):
            for rule in range(1,13):
                key=caseid(g,rule,phase)
                original=controls[g,rule,phase]
                events=baseline(tape,left,right,rule,original,days[g,phase])
                convert={'no_entry':'canceled','unpriced':'unresolved','time':'closed','stop':'closed'}
                trace=[[r['decision'],r['symbol'],r['stake'],convert[r['reason']],r['keep']] for r in events]
                ensure(trace==pre[key]['events'],'schedule drift '+key)
                expected,mixed,parts=expected_value(events)
                out[key]=dict(original=original['net'],sol=original['hold_sol'],mixed=mixed,
                              expected=[expected.numerator,expected.denominator],groups=len(parts),
                              strata=[list(p[:-1]) for p in parts],
                              standard=repriced(events,tape.ref),stress=repriced(events,tape.ref,True))
                details[key]=describe(out[key],pre[key],phase)
    agree={f'{g}|{rule}':all(details[caseid(g,rule,ph)]['pass_period']
                           for ph in ('validation','later')) for g in REF for rule in range(1,13)}
    return out,dict(periods=details,both=agree)

def file_hash(name):
    return digest((WORK/name).read_bytes())

def retain(name,value):
    path=WORK/name
    if not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(value,fp,sort_keys=True,separators=(',',':'),allow_nan=False)
            fp.write('\n')
    ensure(json.loads(path.read_bytes())==value,'retained file mismatch '+name)
    return file_hash(name)

def locked(name,payload,create=False):
    p=WORK/name
    if create and not p.exists():
        retain(name,{'utc':datetime.now(UTC).isoformat(),'bound':payload})
    ensure(json.loads(p.read_bytes())['bound']==payload,'seal mismatch '+name)
    return file_hash(name)

def require_python():
    ensure(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
           sys.dont_write_bytecode,'Requires isolated Python 3.12 -I -S -B')

def seal(create):
    specifications()
    info=dict(round1=R1,original=RECEIPT,proposal=PROPOSAL,plan=PLAN,schema=SCHEMA,
              files={n:file_hash(n) for n in ('independent.py','fixtures.py','Design.md')})
    if create:
        import runpy
        test=runpy.run_path(str(WORK/'fixtures.py'))
        info['synthetic']=test['exercise'](globals())
    else:
        info['synthetic']=json.loads((WORK/'Frozen.json').read_bytes())['bound']['synthetic']
    return locked('Frozen.json',info,create)

def main():
    require_python()
    ensure(len(sys.argv)==2 and sys.argv[1] in ('seal','screen','score'),'use seal, screen or score')
    action=sys.argv[1]
    freeze=seal(action=='seal')
    if action=='seal':
        print('sealed',freeze)
        return
    markets,controls=load_once()
    daily=daily_grids(markets)
    timeline=survey(markets,controls,daily)
    inventory=screen(timeline,daily)
    anchors={g+'|'+period:[[d,REF[g],*fields] for d,fields in answers.items()]
             for (g,period),answers in daily.items()}
    meta=dict(freeze=freeze,days=sum(len(v) for v in anchors.values()),paths=len(inventory))
    ensure(meta['paths']==48,'screen count')
    if action=='screen':
        meta.update(schedule=retain('Screen.json',inventory),daily=retain('Days.json',anchors))
        print('screen proof',locked('Before.json',meta,True))
        print('scheduled',sum(x['scheduled'] for x in inventory.values()),'canceled',
              sum(x['canceled'] for x in inventory.values()),'unresolved',
              sum(x['unresolved'] for x in inventory.values()))
        print('later retained 100+',sum(x['rise_closed']>=100 for k,x in inventory.items() if k.endswith('later')))
        return
    ensure((WORK/'Before.json').exists(),'missing initial screen')
    meta.update(schedule=retain('Screen.json',inventory),daily=retain('Days.json',anchors))
    before=locked('Before.json',meta)
    paths,testing=score(markets,controls,daily,inventory)
    ensure(seal(False)==freeze,'changed calculation')
    receipt=dict(before=before,results=retain('Results.json',paths),extra=retain('Decision.json',testing),
                 original_paths_verified=len(paths),original_sales_verified=sum(r['closed'] for r in inventory.values()),
                 original_strata=sum(r['groups'] for r in paths.values()))
    print('score proof',locked('After.json',receipt,True))

if __name__=='__main__':
    main()


