"""Isolated per-slice replay. No operator scoring import. Use Python 3.12 -I -B -S."""
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
LATE = HERE.parent/'pump_replica'
OPEN = HERE.parent/'opener_replica'
GUARDS = {
    LATE/'seal.json':'0103a4b49962dd394d44f2fcaa9b9e18f3a89fa5620b2ba37ac62ee256b68350',
    OPEN/'seal.json':'15c3ec347c46791d9a86ed00906869783112fe3dad3c3ba33cf535d085577eff',
    LATE/'reconstruction.json':'410065fff7d45746221328d77b85a35e18671450c053e8aecffc27f38aa025a9',
    OPEN/'reconstruction.json':'b886386b982285fdf7c17d9f579c3687a3d530f4c2e828c9b90634834c498f80',
    OPEN/'diagnostic.json':'85e59a164d81e9593343d0a02f15558314c1031cab5e2dc5e178bc087eabc557',
}


def check(value,description):
    if not value:
        raise ValueError(description)


def deny(event,args):
    if event in ('socket.connect','socket.getaddrinfo','urllib.Request'):
        raise PermissionError('offline archive only')
    if event=='open' and type(args[0]) is str and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_APPEND|os.O_CREAT|os.O_TRUNC):
        if Path(args[0]).resolve().parent!=HERE:
            raise PermissionError('out of scope write')


def load(p):
    return json.loads(p.read_bytes())


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def pin():
    files = dict(GUARDS)
    for root in (LATE,OPEN):
        manifest = load(root/'seal.json')['details']
        files.update({LAB/k:v for k,v in manifest['inputs'].items()})
        files.update({root/k:v for k,v in manifest.get('files',manifest.get('sources')).items()})
        for name,expected in load(root/'reconstruction.json')['details']['tables'].items():
            files[root/(name+'.csv')]=expected
    for p,want in files.items():
        check(sha(p)==want,'prior evidence '+p.name)
    return {p.relative_to(LAB).as_posix():v for p,v in files.items()}


check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
      sys.dont_write_bytecode and __debug__,'Python 3.12 -I -B -S')
sys.addaudithook(deny)
PRIOR = pin()
sys.path[:0]=[str(LATE),str(OPEN)]
import rebuild as old
import math64 as model
from replay_check import compare,convert,setup_summary


def store(name,body,create=True):
    payload=(json.dumps(body,indent=2,sort_keys=True)+'\n').encode('ascii')
    p=HERE/name
    if create and not p.exists():
        with p.open('xb') as out:
            out.write(payload)
    check(p.read_bytes()==payload,'immutable receipt '+name)
    return sha(p)


def seal(tests=None):
    create=tests is not None
    if not create:
        tests=load(HERE/'seal.json')['tests']
    check(len(tests)>=10 and pin()==PRIOR,'preflight')
    sources={k:sha(HERE/k) for k in ('Design.md','dated.py','checks.py')}
    return store('seal.json',dict(prior=PRIOR,sources=sources,tests=tests),create)


@dataclass(frozen=True,slots=True)
class Config(model.Assumptions):
    rent: int

    def charges(self,mode,flag):
        lengths=((170 if flag else 165),165)[:mode]
        held=sum(ceil((128+n)*self.rent*self.buy/1000) for n in lengths)
        first,second=(ceil(self.network*p/1000) for p in (self.buy,self.sell))
        reserve=self.ticket+2*first+held
        return dict(network_in=first,network_out=second,deposit=held,budget=reserve,
                    budget_fits=reserve<=800000)


def integer_audit(c,mode,extension,order,ledger):
    # Independent integer division in micro-USDC and lamports. No combined rounding.
    a,b=[p*1000000 for p in (c.buy,c.sell)]
    check(a.denominator==b.denominator==1,'precision')
    a,b=int(a),int(b)
    def cost(amount,mark):
        return (amount*mark+999999999)//1000000000
    gas1,gas2=cost(c.network,a),cost(c.network,b)
    first=cost(c.rent*(298 if extension else 293),a) if mode>=1 else 0
    other=cost(c.rent*293,a) if mode==2 else 0
    margin=800000-c.ticket-2*gas1-first-other
    expected='unavailable' if order['phase']=='unavailable' else 'blocked' if margin<0 else order['phase']
    check(ledger['outcome']==expected and ledger['budget']==800000-margin and
          ledger['budget_fits']==(margin>=0) and ledger['network_in']==gas1 and
          ledger['network_out']==gas2 and ledger['deposit']==first+other,'reserve')
    if expected in ('blocked','unavailable'):
        check(not any(k in ledger for k in ('paid','spendable','economic','ending_cash')),'blocked cash')
        return
    spent=c.ticket+gas1+first+other
    check(ledger['paid']==spent and ledger['cash_after_purchase']==8000000-spent,'debit')
    if expected=='unsold':
        check('spendable' not in ledger and 'ending_cash' not in ledger and
              ledger['loss_spendable']==-spent-gas2,'unpriced')
        return
    gross=order['net_lamports']*b*(10000-c.bps)//10000000000000
    cash=gross-gas2-spent
    check(order['lot']==order['sold_lot'] and order['received']==gross and ledger['spendable']==cash
          and ledger['economic']==cash+first+other and ledger['ending_cash']==8000000+cash,'sale')


def source(name):
    totals=Counter()
    if name=='late':
        import verify_marks
        compare(verify_marks.verify(),load(LATE/'marks_check.json')['details'],'marks')
        sys.path.insert(0,str(LAB/'pump_sample'))
        from events import feed,SOL
        markets,top,n=old.identify(feed(totals),SOL)
        orig=load(LATE/'reconstruction.json')['details']
        compare(orig['joined'],dict(totals))
        compare(orig['preselection'],json.loads(json.dumps(old.activity(markets,top))))
        rates=old.basis()
        baseline=orig['scenarios']
    else:
        import replica as opening
        check(opening.seal()==GUARDS[OPEN/'seal.json'],'opening seal')
        labels=Counter()
        tape=opening.join(opening.read('o'),opening.read('d'),totals)
        markets,top,n=opening.choices(opening.inspect(tape,labels))
        orig=load(OPEN/'reconstruction.json')['details']
        compare(orig['coverage'],dict(totals))
        compare(orig['summary'],setup_summary(markets,top,labels))
        marks=opening.prices()
        compare(orig['marks'],marks)
        rates=tuple(Fraction(marks[k]['price']) for k in ('buy','sell'))
        baseline=orig['details']
    check(orig['migration_events']==n,'migration count')
    return markets,top,rates,baseline,dict(totals)


def report(c,rows,mode):
    histories=[]
    choice=None
    admitted=[]
    counts=Counter()
    for flag,selected,order in rows:
        funded=model.fund(c,order,c.charges(mode,flag))
        integer_audit(c,mode,flag,order,funded)
        state={'unsold':'unpriced','blocked':'capacity'}.get(funded['outcome'],funded['outcome'])
        counts[state]+=1
        gain=funded.get('spendable')
        if gain is not None:
            admitted.append(gain)
        if selected:
            choice=dict(status=state,reason=funded['reason'],cash_after_purchase=funded.get('cash_after_purchase'),
                        cash_after_sale=funded.get('ending_cash'),spendable=gain,
                        headroom=800000-funded['budget'])
        histories.append((state,gain))
    result=convert(c,rows,mode)
    detail=result['coverage']
    compare(detail['outcomes'],{k:counts[k] for k in ('priced','unavailable','capacity','unpriced')})
    check(detail['spendable']['total']==(sum(admitted) if admitted else None)
          and detail['spendable']['gains']==sum(v>0 for v in admitted),'coverage')
    check(choice['spendable']==result['single'].get('spendable')
          and choice['status']==result['single']['result'],'choice')
    result['cash']=choice
    result['rent']=c.rent
    return result,histories


def compare_rates(before,after,sets):
    counts=Counter()
    gain_change=Counter()
    for (x,a),(y,b) in zip(*sets,strict=True):
        check(x==y or (x in ('priced','unpriced') and y=='capacity'),'unexpected admission change')
        if a is not None and b is not None:
            check(b<=a,'increasing deposit raised cash')
        counts[x+' to '+y]+=1
        if a is not None and a>0:
            gain_change['blocked' if b is None else 'still positive' if b>0 else 'now nonpositive']+=1
    check(sum(gain_change.values())==before['coverage']['spendable']['gains']
          and gain_change['still positive']==after['coverage']['spendable']['gains'],'gain transitions')
    return dict(input=before['input'],case=before['case'],accounts=before['accounts'],
                all_outcomes=dict(counts),old_gains=dict(gain_change),
                leader=before['single']['result']+' to '+after['single']['result'])


def run(name):
    check(name in ('opening','late'),'slice')
    fixed=seal()
    markets,top,rates,baseline,joined=source(name)
    out,transitions=[],[]
    verified=0
    for i,(ticket,bps,gas) in enumerate((t,b,g) for t in model.ORDERS for b,g in model.INTERVALS):
        base=Config(ticket,bps,gas,*rates,2575)
        trial=Config(ticket,bps,gas,*rates,5080)
        repeat=json.loads(json.dumps(old.scenario(base,markets,top)))
        verified+=compare(baseline[i],repeat,'prior fixture')
        rows=[(m.flag,m is top,model.trade(base,m.buy,m.sell)) for m in markets]
        a,b=map(lambda x:int(x*1000000),rates)
        check((ticket*1000000000//a)*b//1000000000-ticket==base.passive()['net'],'passive')
        for mode in range(3):
            left,lstates=report(base,rows,mode)
            right,rstates=report(trial,rows,mode)
            if name=='opening':
                original=load(OPEN/'reconstruction.json')['details']['scenarios'][3*i+mode]
                compare(original,{k:v for k,v in left.items() if k not in ('cash','rent')})
            if mode==0:
                compare({k:v for k,v in left.items() if k!='rent'},{k:v for k,v in right.items() if k!='rent'})
            out.extend((left,right))
            transitions.append(compare_rates(left,right,(lstates,rstates)))
    check(len(out)==36 and seal()==fixed,'two unchanged sets')
    peak=old.peak_bytes()
    check(peak<650000000,'memory')
    evidence=dict(slice=name,seal=fixed,marks_micro=[int(v*1000000) for v in rates],
                  prior_fixture_fields_checked=verified,joined=joined,leader_slots=top.slots,
                  leader_transactions=top.landed,leader_extension=top.flag,
                  alternatives=len(markets),integer_checks=len(markets)*36,
                  scenarios=out,transitions=transitions)
    print(name,store(name+'.json',evidence),'peak',peak,'bytes')


if __name__=='__main__':
    run(sys.argv[1])
