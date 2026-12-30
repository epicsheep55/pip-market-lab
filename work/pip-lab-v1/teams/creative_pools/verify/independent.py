"""Independent three-pool, two-exit replay. No event object is written or printed."""
import hashlib
import json
import sys
from collections import Counter, defaultdict, namedtuple
from datetime import UTC, datetime
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from source import public_reader, LAB

FROZEN_PLAN = '65bec34687353a915928bff25fe03a66e61b0ff5af8085f604046026696d9584'
PRINCIPAL, CAP, BALANCE = 620_000, 800_000, 8_000_000
RATE, LAM = 10_000, 10**9
View = namedtuple('View', 'x y real fees')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory():
    paths = [HERE/'independent.py',HERE/'source.py',HERE/'tests.py',HERE.parent/'Plan.md']
    for directory, names in {
        'opening_trial':'Design-2.json Design.json Input.json Projection.json projection.py revised.py replay.py',
        'pump_trial':'Design.json Marks.json collect.py marks.py value.py',
        'pump_sample':'Inputs.json Reviewed.json Projection.json events.py access.py columns.py accounting_v2.py',
        'pilot_rules':'Plan.md stage.py',
        'teams/pump_admission':'README.md',
    }.items():
        paths.extend(LAB/directory/name for name in names.split())
    assert digest(HERE.parent/'Plan.md') == FROZEN_PLAN
    return {str(p.relative_to(LAB).as_posix()):digest(p) for p in paths}


def fixed(name, item):
    path = HERE/name
    data = (json.dumps(item,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as f:
            f.write(data)
    assert path.read_bytes()==data


def view(last, now):
    if last is None:
        return 'no_predecessor'
    if now['tx']==last['tx']:
        return 'same_transaction'
    if now['tag']!='none' or last['tag']!='none':
        return 'event_exception'
    if last['post'] != now['prior']:
        return 'reserve_change'
    if last['rates'] != now['rates']:
        return 'rate_change'
    return View(*now['prior'], now['physical'], last['rates'])


def rank(present, deals, identities):
    overall = {p:len(set.union(*buckets)) for p,buckets in present.items()}
    weakest = {p:min(map(len,buckets)) for p,buckets in present.items()}
    old = min(present,key=lambda k:(-overall[k],-len(deals[k]),k))
    ranked = sorted((k for k in present if weakest[k]),key=lambda k:(-weakest[k],-overall[k],k))
    choice, seen = [], set()
    for p in ranked:
        if identities[p] in seen:
            continue
        choice.append(p)
        seen.add(identities[p])
        if len(choice)==3:
            break
    return choice, dict(preselection=len(present),eligible=len(ranked),prior_leader_rank=(
        choice.index(old)+1 if old in choice else None),selected=len(choice),
        slots=[dict(minimum=weakest[p],total=overall[p]) for p in choice])


def select(stream):
    bins = defaultdict(lambda:[set() for _ in range(5)])
    tx = defaultdict(set)
    identity, extension, last = {}, {}, {}
    order = None
    labels = Counter()
    for offset,t,_,node in stream:
        labels[node['tag']] += 1
        p = t.pool
        if offset<300:
            if p in identity:
                assert identity[p]==t.mint
            identity[p],extension[p] = t.mint,t.token_2022
            bins[p][offset//60].add(t.slot)
            tx[p].add((t.slot,t.idx))
            last[p] = node
            continue
        if order is None:
            order, stats = rank(bins,tx,identity)
            assert len(order)==3
            cells = {k:{} for k in order}
        if p not in cells:
            continue
        assert identity[p]==t.mint
        band = (offset-305)//60
        if 0<=band<=15 and band not in cells[p]:
            cells[p][band] = (offset, view(last[p],node))
        last[p] = node
    observations, types, starts = {}, {}, {}
    for i,p in enumerate(order,1):
        starts[i] = cells[p].get(0,(10**5,None))[0]
        types[i] = extension[p]
        observations[i] = [cells[p].get(j,(None,'absent'))[1] for j in range(16)]
    stats['quality'] = [dict(Counter((v if isinstance(v,str) else 'valid') for v in row))
                        for row in observations.values()]
    stats['tags'] = dict(labels)
    return stats, observations, types, starts


def ceiling(u,v):
    quotient, remainder = divmod(u,v)
    return quotient+int(remainder>0)


def network(mark):
    return ceiling(mark*50_000,LAM)


def deposit(mark, modern, shared):
    return ceiling((767_350 if modern else 754_475)*mark,LAM)+(ceiling(754_475*mark,LAM) if shared else 0)


def admission(mark):
    frozen = F(mark*5_050_000,LAM)
    out = []
    for principal in [400_000,420_000,620_000]:
        required = principal+frozen
        fee = network(mark)
        bounds = {}
        for kind, locked in [('reuse',0),('target',deposit(mark,False,False)),
                             ('extended',deposit(mark,True,False)),('both',deposit(mark,False,True)),
                             ('extended_both',deposit(mark,True,True))]:
            bounds[kind] = (97*principal-100*fee > 85*(principal+fee+locked))
        out.append(dict(ticket=principal, required_exact=str(required), fit=required<=CAP,
                        reverse=95*principal//100+2*fee, stop_possible=bounds))
    return out


def acquire(p, mark, cut):
    if isinstance(p,str):
        return p
    in_lamports = PRINCIPAL*(RATE-cut)*LAM//(mark*RATE)
    approx = in_lamports*RATE//(RATE+sum(p.fees))
    charges = sum(ceiling(approx*r,RATE) for r in p.fees)
    net = min(in_lamports-charges,approx)-1
    if net<=0:
        return 'net_zero'
    received = p.x*net//(p.y+net)
    if received<=0:
        return 'lot_zero'
    if F(received,p.x) < F(99*net,100*p.y):
        return 'impact'
    return received


def sell(p, size, mark, cut):
    if isinstance(p,str):
        return p
    raw = size*p.y//(size+p.x)
    if raw<=0:
        return 'gross_zero'
    fees = [ceiling(raw*r,RATE) for r in p.fees]
    if raw-fees[0]>p.real:
        return 'reserve'
    net = raw-sum(fees)
    if net<=0:
        return 'cost'
    if F(raw,p.y) < F(99*size,100*p.x):
        return 'impact'
    credited = net*(RATE-cut)*mark//(RATE*LAM)
    return credited if credited>0 else 'rounded_zero'


def trigger(spot, collected, basis, policy):
    if spot<=F(85*basis,100):
        return 'stop'
    if policy=='separate' and collected>basis:
        return 'gain'
    return None


def decide(tape, prices, size, cut, basis, coverage, policy):
    committed, action, from_minute = 15,'calendar',None
    gaps = 0
    for j in range(1,14):
        ref = tape[j]
        cash = sell(ref,size,prices[j],cut)
        if isinstance(cash,str):
            gaps += 1
            if coverage=='strict':
                return dict(outcome='missing_check',reason=cash,gaps=gaps,trigger=None,request=None,deadline=None)
            continue
        spot = F(ref.y*prices[j]*size,ref.x*LAM)
        result = trigger(spot,cash-network(prices[j]),basis,policy)
        if result:
            committed, action, from_minute = j+2,result,j
            break
    row = dict(trigger=action,request=from_minute,deadline=committed,gaps=gaps)
    proceeds = sell(tape[committed],size,prices[committed],cut)
    if isinstance(proceeds,str):
        return dict(row,outcome='missing_sale',reason=proceeds)
    fee = network(prices[committed])
    return dict(row,outcome='sold',gross_usd=proceeds,exit_fee=fee,received=proceeds-fee,after=proceeds-fee-basis)


def replay(refs, types, starts, prices, setup, cut, coverage, policy):
    shared = setup=='new'
    funds = BALANCE
    out = {}
    fee = network(prices[0])
    for i in sorted(refs,key=lambda k:(starts[k],k)):
        amount = acquire(refs[i][0],prices[0],cut)
        if isinstance(amount,str):
            out[i] = dict(rank=i,outcome='no_entry',reason=amount)
            continue
        locked = deposit(prices[0],types[i],shared) if setup=='new' else 0
        reserve = PRINCIPAL + 2*fee + locked
        if reserve>min(funds,CAP):
            out[i] = dict(rank=i,outcome='no_entry',reason='capacity')
            continue
        basis = reserve-fee
        funds -= basis
        shared = False
        decision = decide(refs[i],prices,amount,cut,basis,coverage,policy)
        out[i] = dict(rank=i,locked=locked,basis=basis,**decision)
    orders = [out[i] for i in sorted(out)]
    entered = [r for r in orders if 'basis' in r]
    complete = [r for r in entered if r['outcome']=='sold']
    pending = [r for r in entered if r['outcome']!='sold']
    paid = sum(r['basis'] for r in entered)
    recovered = sum(r['received'] for r in complete)
    open_debits = sum(r['basis'] for r in pending)
    change = sum(r['after'] for r in complete)
    economic = sum(r['after']+r['locked'] for r in complete)
    cash = funds+recovered
    assert cash==BALANCE+change-open_debits
    return dict(policy=policy,coverage=coverage,setup=setup,cut=cut,slots=orders,
                purchases=len(entered),sold=len(complete),open=len(pending),
                paid=paid,locked=sum(r['locked'] for r in entered),received=recovered,closed_change=change,
                open_debits=open_debits,economic_closed=economic,cash=cash,terminal=None if pending else cash)


def calculate(label):
    marks,stream,filters = public_reader(label)
    stats,refs,types,starts = select(stream)
    prices = [marks[300+j*60] for j in range(16)]
    benchmark = (PRINCIPAL*LAM//prices[0])*prices[-1]//LAM - PRINCIPAL
    records, pairs = [], []
    for setup in ['new','reuse']:
        for cut in [75,150]:
            for coverage in ['strict','observed']:
                legs = [replay(refs,types,starts,prices,setup,cut,coverage,policy) for policy in ['clock','separate']]
                records.extend(legs)
                match = all(z['sold']==3 for z in legs)
                diff = cleaned = None
                if match:
                    amounts = [y['after']-x['after'] for x,y in zip(legs[0]['slots'],legs[1]['slots'])]
                    diff = sum(amounts)
                    assert diff==legs[1]['terminal']-legs[0]['terminal']
                    cleaned = diff-max([0,*amounts])
                pairs.append(dict(setup=setup,cut=cut,coverage=coverage,complete=match,
                                  difference=diff,without_best=cleaned))
    return dict(window=label,counts=stats,filters=dict(filters),passive_per_ticket=benchmark,
                admission=admission(prices[0]),portfolios=records,pairs=pairs)


def main(mode):
    assert sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site
    assert sys.version_info[:2]==(3,12) and __debug__
    source = inventory()
    before = HERE/'Before.json'
    if mode=='seal':
        if not before.exists():
            fixed('Before.json',dict(sources=source,python=sys.version.split()[0],sealed=datetime.now(UTC).isoformat()))
        assert json.loads(before.read_bytes())['sources']==source
        print('Input and method seals verified')
        return
    assert mode in ('opening','late') and json.loads(before.read_bytes())['sources']==source
    summary = calculate(mode)
    assert source==inventory()
    fixed(mode+'.json',dict(before=digest(before),units='USD millionths',data=summary))
    print(mode,'offline reconstruction complete')


if __name__=='__main__':
    try:
        main(sys.argv[1])
    except Exception as e:
        print('Verifier stopped',type(e).__name__)
        frame = e.__traceback__
        while frame:
            print(Path(frame.tb_frame.f_code.co_filename).name,frame.tb_lineno)
            frame = frame.tb_next
        sys.exit(1)
