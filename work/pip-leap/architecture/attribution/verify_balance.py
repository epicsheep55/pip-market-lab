"""Replay the public accounting example from Cost.json and check every output row."""
from inventory import *
from decimal import Decimal,localcontext
import csv,io
FORMULA='9a7f71b193177281ff0d67c21b4bb8e4ceeb75908576b8ce7c6e80c65f9101dc'

def pin():
    protocol()
    raw=read(ROOT/'Formula.json')
    z=decode(raw)
    require(digest(raw)==FORMULA and z['plan']==PLAN,'formula')
    require(set(z['files'])=={'inventory.py','test_inventory.py','recount.py'},'files')
    for fn,h in z['files'].items():require(digest(read(ROOT/fn))==h,fn)
    stamp=datetime.fromisoformat(z['at'])
    start=datetime.fromisoformat(decode(read(ROOT/'Plan.json'))['when'])
    require(start<stamp and stamp.timestamp()<CLOCK[3],'formula time')

def decimal(v,scale=1,places=12):
    if v is None:return ''
    require(type(v)in (F,int),'numeric input')
    v=F(v)/scale
    with localcontext() as ctx:
        ctx.prec=150
        return f'{Decimal(v.numerator)/Decimal(v.denominator):.{places}f}'

def reconcile(t):
    last=State()
    for r in t['rows']:
        if t['scope']=='reset':last=State()
        if r['state']=='stopped':
            require(last is None,'stopped without gap')
            continue
        require(last is not None and asdict(last)==r['start'],'ledger alignment')
        if r['state']=='unknown':
            require('delta'not in r and 'balance'not in r,'unknown credited')
            last=None
            continue
        end=State(**r['balance'])
        if r['state']=='skipped':
            require(end==last and r['why'],'cost gate')
        else:
            require(r['state']=='priced','state')
            require(last.cash-r['stake']+r['received']==end.cash and last.free-end.free==
                    100000+DEPOSITS[r['case']],'settlement balances')
        y=r['delta']
        p,q=r['initial'],r['end']
        require((end.cash-USD)*1000+(end.free-SOL)*q==1000*y['relative'],'independent attribution')
        require((end.cash-USD)*1000+end.free*q-SOL*p==1000*y['change'],'independent total')
        require(y['idle']==10000*(q-p) and y['change']-y['idle']==y['relative'],'native drift')
        require(y['credited']==end.cash-USD-end.rounds*100*q,'fee difference')
        last=end
    if t['scope']=='carry'and last is not None and t['rows'][-1]['index']==9:
        require(t['final']==t['rows'][-1]['delta'],'end')
    else:require(t['final']is None,'not final')

def result(raw,n):
    pin()
    d=account(decode(raw),n)
    for group in ('carry','reset'):
        for t in d[group]['paths']:reconcile(t)
    d.update(source=digest(raw),formula=FORMULA)
    return d

MONEY=('opening','idle_end','closing','idle','gross','fees','deposit','relative','credited','change')
def table(d):
    b=io.StringIO(newline='')
    w=csv.writer(b,lineterminator='\r\n')
    w.writerow(['scope','asset','style','setup','account_case','pair','status','reason','first_utc','last_utc',
      'initial_SOL_USD','entry_SOL_USD','exit_SOL_USD','cap_USD','principal_micro_USDC','lot_atomic','received_micro_USDC',
      'cash_micro_USDC','free_lamports','fees_lamports','held_lamports','round_trips']+
     [k+'_USD'for k in MONEY]+['rounded_change_cents','change_and_contribution_sign_differ',
         'marginal_USD','entry_result_USD','mark_adjustment_USD'])
    from datetime import timezone
    def stamp(t):return datetime.fromtimestamp(t,timezone.utc).isoformat().replace('+00:00','Z') if t is not None else ''
    for group in ('reset','carry'):
        for t in d[group]['paths']:
            for m,r in zip(d['marks'],t['rows']):
                z=r.get('balance',{})
                y=r.get('delta',{})
                require(m['index']==r['index'],'index')
                w.writerow([group,t['asset'],t['style'],t['option'],r.get('case',''),r['index'],r['state'],r['why'],
                    stamp(m['opens']),stamp(m['closes'])]+[decimal(r.get(k)) for k in ('initial','begin','end')]+
                    [decimal(r.get('cap'),10**6),r.get('stake','') if r['state']=='priced'else '',r.get('quantity',''),r.get('received','')]+
                    [z.get(k,'') for k in ('cash','free','fees','tied','rounds')]+[decimal(y.get(k),10**6)for k in MONEY]+
                    [y.get('display_change',''),y.get('sign_difference','')]+[decimal(r.get(k),10**6) for k in ('marginal','conversion','offset')])
    return b.getvalue().encode('utf-8-sig')

def verify():
    seen=set()
    for line in read(ROOT/'Checksums.txt').decode().splitlines():
        h,k=line.split('  ')
        require(k not in seen and Path(k).name==k and digest(read(ROOT/k))==h,'hash')
        seen.add(k)
    require(seen=={'Study.md','Formula.json','Plan.json','inventory.py','test_inventory.py','recount.py',
       'verify_balance.py','Cost.json','Balances.json','Balances.csv','Readme.md'},'contents')
    n=uint(decode(read(ROOT/'Balances.json'))['through'],3,10)
    data=result(read(ROOT/'Cost.json'),n)
    require(encode(data)==read(ROOT/'Balances.json') and table(data)==read(ROOT/'Balances.csv'),'publication')
    print('Through',n,'carried',data['carry']['count'],'reset',data['reset']['count'],'full periods',data['carry']['resolved'])

if __name__=='__main__':verify()
