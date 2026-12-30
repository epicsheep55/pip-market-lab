"""Offline, one block at a time. Only count results leave this process."""
from tape import Event,Inputs,run,need,Counter,SKIP
from pathlib import Path
import sys,time,json,hashlib
D=Path(__file__).resolve().parent
T=D.parent/'ticket'
sys.path.insert(0,str(T))
import screen as prior
from screen import number,s,v,main,ref,issue,dollars,hashfile
TICKET='9dbf2adaab5e4dc67db77022bc576e35d9d1ee9f3676179be171d861dbff883c'
SEAL=D/'Defer.json'
def definition():
    need(hashfile(T/'Ticket.json')==TICKET and prior.inputs()==json.loads(v.read(T/'Ticket.json'))['files'],'prior input')
    need(hashfile(prior.EX/'Support.json')==prior.SUPPORT,'association lock')
    need(s.sources()==json.loads(v.read(prior.EX/'Support.json'))['files'],'alignment method')
    need(json.loads(v.read(prior.EX/'Extra.json'))['files']==issue.inputs(),'route outcome')
    need(json.loads(v.read(prior.EX/'Rules.json'))['files']==main.design(),'reference selection')
    return {n:hashfile(D/n)for n in ('Design.md','count.py','tape.py','test_tape.py')}|{'ticket':TICKET}
def save(path,out):
    need(path.resolve()==path,'target')
    if path.exists():need(v.read(path)==v.encode(out),'prior file')
    else:
        with path.open('xb')as f:f.write(v.encode(out))
    print(hashfile(path))
def reconstructed(c,observed):
    calm=number(c.btc_change_pct,-2,100)and number(c.sol_change_pct,-3,100)and number(c.volatility_pct,0,12)
    proposed=820000 if calm and number(c.liquidity_usd,100000)and number(c.whale_wallets,3)else(
             750000 if calm and number(c.liquidity_usd,50000)else 500000)
    try:actual=dollars(observed)
    except (ArithmeticError,TypeError,ValueError):return None
    return proposed if proposed==actual else None
def replay(tag,pin):
    need(tag in ('a','b')and hashfile(SEAL)==pin,'period and lock')
    stamp=json.loads(v.read(SEAL))
    need(stamp['files']==definition()and stamp['at']<v.verify()['study'][1][1],'rules')
    begin,end,base,warm=v.ready_for(tag,main.VETO)
    link=T/f'ticket-{tag}.json';ticket=json.loads(v.read(link))
    counts=ticket['groups']
    support=prior.EX/f'support-{tag}.json'
    need(ticket['source']==hashfile(support)and ticket['design']==TICKET,'reference release')
    rows,anomalies,reasons=main.sample(begin,end)
    need(v.encode(ref.countrows(rows,begin,end))==v.encode(warm['stats']),'sample')
    need(s.categorize(rows,reasons,warm['stats'],end)==json.loads(v.read(support))['groups'],'membership totals')
    aligned=prior.alignment(rows)
    events=[]
    for r in rows:
        c=r.coin
        key=(r.cycle,c.mint)
        meta=reasons[key]
        planned=reconstructed(c,meta.get('amount'))
        x=Inputs(c.mint,ref.identity(c)if ref.usable_time(r)else (),planned,r.cycle,
            c.observed_at,r.at,c.price,c.liquidity_usd)
        outcome=issue.status(r.signals,c,meta|dict(at=r.at))
        events.append(Event(x,outcome,key in aligned))
    for name,group in (('all',events),('aligned',[e for e in events if e.aligned])):
        need(Counter(e.result for e in group)==counts[name]['outcome'],'same route outcomes')
    summary=run(events)
    summary['unconfirmed_amounts']=sum(e.item.size is None for e in events if e.result not in SKIP)
    summary['attempted_tokens']=len({e.item.mint for e in events if e.result not in SKIP})
    report=dict(period=tag,source=hashfile(link),pin=pin,stats=summary)
    save(D/f'period-{tag}.json',report)
    print(summary)
if __name__=='__main__':
    args=sys.argv[1:]
    if args==['freeze']:
        now=time.time()
        need(now<v.verify()['study'][1][1]and not SEAL.exists(),'lock time')
        save(SEAL,dict(at=now,files=definition()))
    elif len(args)==2:replay(*args)
    else:raise SystemExit('period')
