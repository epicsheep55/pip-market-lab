"""Independent PIP-156 review. Python 3.12 -B -I -S. No third-party modules."""
from collections import deque
from datetime import datetime, timezone
from hashlib import sha256
from itertools import groupby
import json
from math import floor, isfinite
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
RULE = '8c3cad349f5735207c3f7a66c3e075d78c3b06dab75d1e02aa5a6a112e00eefc'
PROTOCOL = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
RECEIPT = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
SPAN = 52
H = 3600
WINDOWS = {'majors': ('2026-02','2026-08'), 'solana': ('2026-06','2026-12')}
PERIODS = [24,12,24,12,48,12,24,24,12,96,24,24]


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(content):
    return sha256(content).hexdigest()


def pinned(path, expected):
    ensure(path.is_file() and path.resolve() == path,'input not regular local file')
    raw = path.read_bytes()
    ensure(digest(raw)==expected,'changed input '+path.name)
    return raw


def unique(fields):
    d = dict(fields)
    ensure(len(d)==len(fields),'duplicated field')
    return d


def source(path, expected):
    return json.loads(pinned(path,expected),object_pairs_hook=unique)


def record(name, obj):
    path = HERE/name
    raw = (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as fp:
            fp.write(raw)
    ensure(path.read_bytes()==raw,'inconsistent output '+name)
    return digest(raw)


def reading(values, limit):
    if len(values) != limit:
        return None
    return [sum(g>0 for g,n in values),sum(n>0 for g,n in values),sum(n for g,n in values)]


def chronological(choices, exits, limit=SPAN):
    """Group observations by hour, answering all queries before settling that hour."""
    by_time={}
    for t in choices:
        by_time.setdefault(t,[0,[]])[0]+=1
    for t,price_only,booked in exits:
        by_time.setdefault(t,[0,[]])[1].append((price_only,booked))
    memory=deque(maxlen=limit)
    result=[]
    for t in sorted(by_time):
        count,sales=by_time[t]
        result.extend(reading(memory,limit) for _ in range(count))
        memory.extend(sales)
    return result


def isolated(t, prior, limit=SPAN):
    """Reverse scan of settled rows, independent of the forward rolling implementation."""
    n = gross = net = total = 0
    for when,raw,amount in reversed(prior):
        if when>=t:
            continue
        n+=1
        gross+=int(raw>0)
        net+=int(amount>0)
        total+=amount
        if n==limit:
            return [gross,net,total]
    return None


def check_chronology(choices, exits, series):
    # No calendar fills, replacement outcomes or recalibration.
    ensure(len(series)==len(choices),'trailing reading')
    for index,(t,history) in enumerate(zip(choices,series,strict=True)):
        earlier=exits[:index]
        ensure(all(when<t for when,_,_ in earlier),'unsettled prior exit')
        expected=isolated(t,earlier)
        ensure(expected==history,'isolated replay differed')
        trim=chronological(choices[:index+1],earlier)
        ensure(trim==series[:index+1],'deleting suffix changed history')
        amended=earlier+[(when,10001+abs(g),-10002-abs(n)) for when,g,n in exits[index:]]
        ensure(chronological(choices,amended)[:index+1]==trim,'suffix substitution changed history')
        extended=amended+[(choices[-1]+200*H,-999999,-999999)]
        ensure(chronological(choices,extended)[:index+1]==trim,'suffix append changed history')


def longest(nets):
    return max((sum(1 for _ in values) for losing,values in groupby(nets,lambda v:v<0)
                if losing),default=0)


def count(series):
    full=[q for q in series if q is not None]
    return dict(full_readings=len(full),gross_majority=sum(q[0]>26 for q in full),
                net_majority=sum(q[1]>26 for q in full),
                vanished_majority=sum(q[0]>26>=q[1] for q in full),
                net_majority_nonpositive=sum(q[1]>26 and q[2]<=0 for q in full))


def synthetic():
    # Three prior observations give one net win. Including the as-yet-unseen
    # fourth sale wrongly creates a majority of two without any change to the past.
    choices=[0,4,8,12]
    exits=[(2,-2,-3),(6,1,0),(10,3,2),(14,5,4)]
    honest=chronological(choices,exits,3)
    wrong=reading([(g,n) for _,g,n in exits[-3:]],3)
    ensure(honest==[None,None,None,[2,1,-1]] and wrong==[3,2,6],'future leak example')
    ensure(chronological(choices,exits[:3],3)==honest,'missing last sale')
    ensure(chronological(choices,exits[:3]+[(14,-7,-8)],3)==honest,'changed future')
    ensure(chronological([10,11],exits,3)==[None,[2,1,-1]],'same-hour stop')
    ensure(longest([-1,-2,0,-3,-4,-5,1])==3 and longest([])==0,'zero interrupts losses')
    ensure(longest([0,1])==0,'all nonnegative')
    prior=[(i*2+1,3,1) for i in range(26)]+[(i*2+1,-1,-2) for i in range(26,52)]
    tied=chronological([104],prior)
    ensure(tied==[[26,26,-26]] and count(tied)['gross_majority']==0 and
           count(tied)['net_majority']==0,'strict half')
    ensure(count([[27,26,-1],[30,27,0],[27,27,-1],None])==dict(
           full_readings=3,gross_majority=3,net_majority=2,vanished_majority=1,
           net_majority_nonpositive=2),'majority diagnostics')
    ensure(chronological([2*i for i in range(52)],prior)==[None]*52,'no trailing observation')
    ensure(chronological([104],prior[:-1])==[None],'short history')
    check_chronology([2*i for i in range(53)],prior,[None]*52+tied)
    return dict(scope='synthetic only',last_decision=12,history_length=3,
                exits_as_time_price_net=exits,strict_prior=honest[-1],incorrect_current=wrong,
                tie=tied[0],changed_current_and_future_invariant=True,
                zero_breaks_loss_run=True,same_hour_excluded=True,no_trailing_reading=True)


def freeze():
    pinned(HERE.parent/'Plan.md',RULE)
    demo=record('Synthetic.json',synthetic())
    return record('Seal.json',dict(protocol=PROTOCOL,receipt=RECEIPT,plan=RULE,
                                  code=digest(Path(__file__).read_bytes()),synthetic=demo))


def date(ym):
    return int(datetime.fromisoformat(ym+'-01').replace(tzinfo=timezone.utc).timestamp())


def path(book, key, number):
    ensure(book['id']==number and book['duration']==PERIODS[number-1],'duration')
    active,=[r for r in book['outcomes'] if r['phase']=='later' and r['scenario']=='standard']
    ensure(active['group']==key and active['id']==number and active['bps']==20 and active['fee']==3100,
           'wrong ledger')
    ensure((active['start'],active['end'])==WINDOWS[key],'window')
    start,end=map(date,WINDOWS[key])
    cash=8000000
    choices=[]
    exits=[]
    def purchase(t,e,stake):
        ensure(all(type(v) is int for v in (t,e,stake)) and t%21600==0 and start<=t
               and e==t+3600 and e+H*PERIODS[number-1]<end and
               (not exits or exits[-1][0]<t),'purchase clock')
        ensure(stake==min(620000,(min(820000,cash//10)-6200)//10000*10000)
               and stake>=420000,'stake bounds')
        choices.append(t)
    for t,symbol,e,x,kind,stake,ratio,net,balance in active['trades']:
        purchase(t,e,stake)
        ensure(type(x) is int and x%H==0 and type(net) is int and type(balance) is int and
               type(ratio) in (int,float) and isfinite(ratio) and ratio>0,'sale fields')
        scheduled=e+H*PERIODS[number-1]
        ensure((kind=='time' and x==scheduled) or (kind=='stop' and e<=x<scheduled),'sale clock')
        cash+=net
        ensure(cash==balance,'ledger conservation')
        gross=floor(stake*ratio)-stake
        ensure(gross>net,'friction monotonicity')
        exits.append((x,gross,net))
    gap=active['unresolved']
    if gap is not None:
        purchase(gap['decision'],gap['entry'],gap['size'])
        ensure(gap['entry']<=gap['unknown']<=gap['entry']+H*PERIODS[number-1],'missing close')
    gross=[g for _,g,n in exits]
    net=[n for _,g,n in exits]
    saved=sum(net)
    ensure(active['n']==len(exits) and saved==active['closed_net']==cash-8000000
           and active['net']==(saved if gap is None else None)
           and sum(gross)-saved==active['cost_total'],'ledger checks')
    signs={}
    for tag,values in (('gross',gross),('net',net)):
        signs[tag+'_positive']=sum(x>0 for x in values)
        signs[tag+'_zero']=values.count(0)
        signs[tag+'_negative']=sum(x<0 for x in values)
    ensure(active['wins']==signs['net_positive'] and active['flat']==signs['net_zero'],'sale signs')
    flips=sum(g>0>=n for _,g,n in exits)
    ensure(flips==signs['gross_positive']-signs['net_positive'],'net reversals')
    readings=chronological(choices,exits)
    check_chronology(choices,exits,readings)
    observed=count(readings)
    ensure(observed['full_readings']==max(len(choices)-SPAN,0),'reading count')
    return (dict(**signs,closed=len(exits),unresolved=gap is not None,
            flipped=flips,net_sum=active['net'],gross_sum=sum(gross) if gap is None else None,
            gross_closed=sum(gross),net_closed=saved,longest_loss=longest(net),**observed),
            readings)


def census(rows):
    return dict(accounts=len(rows),no_full_reading=sum(r['full_readings']==0 for r in rows),
                max_negative_run=max((r['longest_loss'] for r in rows),default=None),
                **{k:sum(r[k] for r in rows) for k in (
                 'closed','gross_positive','gross_zero','gross_negative','net_positive','net_zero',
                 'net_negative','flipped','full_readings','gross_majority','net_majority',
                 'vanished_majority','net_majority_nonpositive')})


def reproduce(expected):
    ensure(freeze()==expected,'method changed')
    pinned(LAB/'protocol.json',PROTOCOL)
    receipt=source(LAB/'run01'/'receipt.json',RECEIPT)
    ensure(receipt['plan']==PROTOCOL and len(receipt['records'])==12 and
           {r['worker'] for r in receipt['records']}==set(range(1,13)),'arm inventory')
    answers,readings={},{}
    for item in receipt['records']:
        rid=item['worker']
        book=source(LAB/'run01'/f'arm-{rid:02d}.json',item['sha'])
        ensure(book['arm']==rid and book['plan']==PROTOCOL and set(book['books'])==set(WINDOWS),
               'original file identity')
        for group in WINDOWS:
            key=f'{group}/{rid:02d}'
            answers[key],readings[key]=path(book['books'][group],group,rid)
    ensure(len(answers)==24 and freeze()==expected,'method drift or missing path')
    details=dict(seal=expected,by_account=record('Accounts.json',answers),
                 readings=record('Readings.json',readings),
                 immediate_scope='overlapping records, descriptive only',
                 original_paths=len(answers),decision_checks=sum(map(len,readings.values())),
                 all_recorded=census(list(answers.values())),
                 resolved=census([r for r in answers.values() if not r['unresolved']]),
                 unresolved_prefixes=census([r for r in answers.values() if r['unresolved']]))
    print(record('Proof.json',details))
    print(json.dumps(details,sort_keys=True))


if __name__=='__main__':
    ensure(sys.version_info[:2]==(3,12) and __debug__ and sys.flags.no_site and sys.flags.isolated
           and sys.dont_write_bytecode,'use Python 3.12 -B -I -S')
    if sys.argv[1:]==['seal']:
        print(freeze())
    elif len(sys.argv)==3 and sys.argv[1]=='check':
        reproduce(sys.argv[2])
    else:
        raise SystemExit('seal or check <expected initial seal>')
