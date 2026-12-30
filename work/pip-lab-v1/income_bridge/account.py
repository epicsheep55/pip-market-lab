"""PIP-306 offline only. No cash flows outside the simulation."""
from pathlib import Path
from decimal import Decimal as D, getcontext, ROUND_HALF_UP
import sys,hashlib,json
getcontext().prec=56
DIR=Path(__file__).resolve().parent
SRC=DIR.parent/'teams'/'fund_reality'/'Factors.json'
FLOOR=D(40000)
MODES=('save','spend','both')
STRESS=('recorded','poor_start','zero_best','both')
CHARGES={'base':(D('.0005'),D('0')),'adverse':(D('.002'),D('.005'))}
def sha(b):
    return hashlib.sha256(b).hexdigest()
def need(ok,why):
    if not ok:raise ValueError(why)
def money(a):
    return str(D(a).quantize(D('.01'),rounding=ROUND_HALF_UP))
def read():
    buf=SRC.read_bytes()
    need(sha(buf)=='f4782f56663de1f2b6bc0f3362007e4cf1b15057378b569ec662e62b584d8e96','input revision')
    data=json.loads(buf)
    paths={}
    for fund in ('IJS','IJR'):
        a=[D(q)/10000 for k in ('annual_2001_2010','annual_2011_2015','annual_2016_2025') for q in data[fund][k]]
        need(len(a)==25 and min(a)>0,'complete')
        paths[fund]=a
    return paths

def chronology(raw,stress,dev,drag):
    need(stress in STRESS and dev in (-1,0,1),'scenario')
    delta=dev*D('0.00005')
    net=[(z+delta)*(1-drag) for z in raw]
    if stress in ('zero_best','both'):
        net[raw.index(max(raw[:15]))]=1-drag
    if stress in ('poor_start','both'):
        j=15+raw[15:].index(min(raw[15:]))
        net.insert(15,net.pop(j))
    return net

def account(g,rate,mode,usd,detail=False):
    need(mode in MODES and type(usd)is int and 0<=usd<=4000,'income')
    saved=12*usd if mode!='spend' else 0
    paid=12*usd if mode!='save' else 0
    reserve=48000-paid
    def buy(total):return (total-1)/(1+rate)
    def mark(x):return x*(1-rate)-1
    annual=buy(saved) if saved else D(0)
    value=buy(FLOOR)
    for t,z in enumerate(g[:15]):
        value*=z
        if t<14:value+=annual
    original=mark(value)+saved
    low=None
    log=[]
    def fail(kind,date):
        return (dict(ok=False,year=date,reason=kind,pre=money(original),low_through_stop=money(low)) if detail else False)
    for y,z in enumerate(g[15:],2016):
        difference=reserve-(saved if y==2016 else 0)
        if difference>0:value-=(difference+1)/(1-rate)
        elif difference<0:value+=buy(-difference)
        current=mark(value)
        if detail:low=min(low,current) if low is not None else current
        if current<FLOOR:return fail('reserve',y)
        value*=z
        close=mark(value)
        if detail:low=min(low,close)
        if close<FLOOR:return fail('close',y)
        if detail:log.append([y,money(current),money(close)])
    if close<original:return fail('restore',2025)
    if not detail:return True
    added=D(saved*15)
    earned_now=paid*10
    drawn=reserve*10
    prior_cash=min(saved,reserve)
    gains=close-original+drawn
    need(drawn+earned_now==480000 and 0<=prior_cash<=drawn,'sources')
    return dict(ok=True,extra_supplied=money(added),original_and_extra=money(added+FLOOR),
                pre=money(original),growth_before=money(original-FLOOR-added),
                new_earned_spent=money(earned_now),prior_cash_spent=money(prior_cash),
                from_fund_sales=money(drawn-prior_cash),account_spent=money(drawn),
                lowest=money(low),end=money(close),gain_during=money(gains),
                above_pre=money(close-original),checkpoints=log)

def threshold(g,rate,mode):
    passing=[i for i in range(4001) if account(g,rate,mode,i)]
    if not passing:return None
    need(passing==list(range(passing[0],4001)),'nonmonotone')
    return passing[0]

def study():
    rows=[]
    for fund,raw in read().items():
        for k,(r,d) in CHARGES.items():
            for s in STRESS:
                paths=[chronology(raw,s,dev,d)for dev in (-1,0,1)]
                for m in MODES:
                    low,best,high=(threshold(g,r,m) for g in paths)
                    need((low or 4001)>=(best or 4001)>=(high or 4001),'rounding order')
                    def replay(n):return account(paths[1],r,m,n,True)
                    outcome={'fund':fund,'charge':k,'path':s,'mode':m,'minimum':best,'lower_growth':low,
                             'higher_growth':high,'at_zero':replay(0),'at_thousand':replay(1000)}
                    if best is not None:
                        need(best>0,'funded with no outside money')
                        outcome.update(passing=replay(best),preceding=replay(best-1),shortfall=replay(best*9//10))
                        need(outcome['passing']['ok'] and not any(outcome[key]['ok']for key in ('preceding','shortfall')),'neighbor')
                    rows.append(outcome)
    need(len(rows)==48,'panels')
    idle={'save':None,'spend':4000,'both':4000}
    for m,h in idle.items():
        feasible=[]
        for n in range(4001):
            start=40000+(180*n if m!='spend' else 0)
            end=start-120*(4000-(n if m!='save' else 0))
            if end>=start:feasible.append(n)
        need(feasible==([] if h is None else [h]),'cash check')
    return dict(**lockdata(),unit='USD nominal, after modeled trading costs, pre-tax. External earnings net by assumption.',
                tested=len(rows)*3*4001,idle=idle,cases=rows)

def lockdata():
    return {'code':sha(Path(__file__).read_bytes()),'plan':sha((DIR/'Plan.md').read_bytes()),'source':sha(SRC.read_bytes())}
def serialize(v):return (json.dumps(v,sort_keys=True,indent=2,ensure_ascii=True)+'\n').encode()
def main(op):
    need(sys.flags.no_site and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12),'Python')
    need(op in ('lock','run','check'),'operation')
    lock=DIR/'Prior.json'
    stamp=serialize(lockdata())
    if op=='lock':
        with lock.open('xb')as f:f.write(stamp)
        print('Plan, data and calculator',sha(stamp))
        return
    need(lock.read_bytes()==stamp,'test revisions need their own version')
    raw=study()
    packet=serialize(raw)
    file=DIR/'Results.json'
    if op=='run':
        with file.open('xb')as f:f.write(packet)
    need(file.read_bytes()==packet,'reproduction')
    print('Verified',len(raw['cases']),'cases',raw['tested'],'increments',sha(packet))
    for row in raw['cases'][::3]:
        key=(row['fund'],row['charge'],row['path'])
        cases=[q for q in raw['cases'] if (q['fund'],q['charge'],q['path'])==key]
        print(*key,*[q['minimum'] for q in cases])
if __name__=='__main__':main(*sys.argv[1:])
