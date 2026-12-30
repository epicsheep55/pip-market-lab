"""Verify frozen simulations against each monthly cash flow before a local display."""
from pathlib import Path
import hashlib,datetime,json,math,csv,io
BASE=40_000_000_000
COSTS={'standard':(2000,3100),'higher':(5000,6200),'lower':(1000,310)}
CALENDAR=[f'{2025+(i+7)//12}-{(i+7)%12+1:02d}'for i in range(16)]
def require(test,label):
    if not test:raise ValueError(label)
def digest(b):
    return hashlib.sha256(b).hexdigest()
def month(t):
    return datetime.datetime.fromtimestamp(t,datetime.UTC).strftime('%Y-%m')
def terms(equity,moving,fees,ratio):
    q,f=fees
    raw=equity*775//10000 if moving else 3_100_000_000
    principal=raw-raw%10000
    require(principal>0 and principal+2*f<=equity//10 and (moving or principal+2*f<=4_100_000_000),'blocked')
    gross=int(principal*ratio)-principal
    credit=int((principal*((1000000-q)/1000000)**2)*ratio)-f
    debit=principal+f
    return [equity,principal,debit,credit,gross,credit-debit,equity+credit-debit]
def without(data,skip,moving,fees):
    v=BASE
    for t in data:
        if t[0]!=skip:v=terms(v,moving,fees,float.fromhex(t[5]))[-1]
    return v-BASE
def check_case(info,moving,fee,ns):
    seen=[]
    total=BASE
    running=BASE
    paid=BASE
    prior=0
    peak=BASE
    draw=0
    n=0
    events=info['trades']
    require(len(events)==ns[-1] and len(info['monthly'])==16,'complete')
    for t in events:
        require(len(t)==13 and t[0]>=prior and t[0]<t[2]<t[3],'clock')
        ratio=float.fromhex(t[5])
        require(math.isfinite(ratio)and ratio>0,'ratio')
        require(terms(total,moving,COSTS[fee],ratio)==t[6:],'per trade')
        prior=t[3]
        total=t[-1]
    for i,m in enumerate(info['monthly']):
        label=CALENDAR[i]
        buys=[t for t in events if month(t[2])==label]
        sales=[t for t in events if month(t[3])==label]
        living=[t for t in events if month(t[2])<=label<month(t[3])]
        require(len(living)<=1,'overlap')
        require(m['month']==label and m['opening']==running and m['n']==len(sales) and m['buys']==len(buys),'month')
        require(m['net']==sum(t[11]for t in sales) and m['debits']==sum(t[8]for t in buys) and m['credits']==sum(t[9]for t in sales),'flows')
        paid+=m['credits']-m['debits']
        n+=len(sales)
        seen+=sales
        for s in sales:
            running+=s[11]
            peak=max(peak,running)
            draw=max(draw,peak-running)
        require(paid==m['cash_end'] and running==m['end']==paid+m['open_cost'] and m['open_cost']==sum(q[8]for q in living),'cash')
        if i in (11,15):
            sub=info['year'if i==11 else 'full']
            prior_m=info['monthly'][:i+1]
            require(n==ns[int(i==15)]==sub['n'] and not living and not sub['first_block'] and not sub['no_best_block'],'complete funding')
            require(running==BASE+sub['net']==sub['end'] and draw==sub['draw'],'balance')
            require(sub['four']==sum(m['net']>=4_000_000_000 for m in prior_m) and sub['negative']==sum(m['net']<0 for m in prior_m),'goals')
            require(sub['minimum']==min(s[7]for s in seen)and sub['maximum']==max(s[7]for s in seen),'size')
            require(sub['gross']==sum(s[10]for s in seen)==sub['net']+sub['fixed']+sub['proportional'],'costs')
            best=max(seen,key=lambda s:s[11])
            require(best[0]==sub['best_decision'] and best[11]==sub['best']>0,'winner')
            require(without(seen,best[0],moving,COSTS[fee])==sub['no_best_net'] and sub['no_best_n']==n-1,'winner test')
    require(running==total and seen==events,'trace')
def read_csv(data):
    return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
def equal(obj,ref):
    return all(str(obj[k])==v or (obj[k] is None and v in ('','null','None')) for k,v in ref.items() if k not in ('case','rate','horizon'))
def read(fetch,team,expected,ns):
    def get(f):return fetch('teams/'+team+'/'+f)
    b=get('Paths.json')
    require(digest(b)==expected,'changed '+team)
    data=json.loads(b)
    require(set(data)=={case+'|'+f for case in ('flat','moving') for f in COSTS},'cases')
    months=read_csv(get('Monthly.csv'));summaries=read_csv(get('Accounts.csv'))
    require(len(months)==96 and len(summaries)==12,'rows')
    traces=[]
    for k,v in data.items():
        case,cost=k.split('|')
        check_case(v,case=='moving',cost,ns)
        cross=next((m for m in v["monthly"] if m["end"]>=44_000_000_000),None)
        if cross is not None and case=='moving':
            next_order=next(t for t in v['trades']if month(t[2])>cross['month'])
            require(cross['open_cost']==0 and next_order[6]==cross['end'],'first larger purchase')
            require(next_order[7]==cross['end']*31//4_000_000*10_000,'next ticket')
        traces.append([t[:6]for t in v.pop('trades')])
        view=[m for m in months if (m['case'],m['rate'])==(case,cost)]
        require(len(view)==16 and all(equal(u,w)for u,w in zip(v['monthly'],view)),'csv')
        for h in ('year','full'):
            row,=[m for m in summaries if (m['case'],m['rate'],m['horizon'])==(case,cost,h)]
            require(equal(v[h],row),'summary csv')
    require(all(x==traces[0]for x in traces),'same decisions')
    return data
def calculate(fetch):
    b=fetch('teams/compound_review/Reference.json')
    require(digest(b)=='49fd8f35b32b07b85e4f202a18be882f1fc499688ae6cf9db4a9a4986a79d028','goal')
    require([r['months']for r in json.loads(b)['horizons']]==[12,24,36,60,120],'horizons')
    wait=fetch('teams/compound_review/Wait.json')
    require(digest(wait)=='f30d8db13307acc6ebb9c9a46f7cacd5b1a3432a10c2a9d4c5cf81c546e0b2f5','growth clock')
    for r in json.loads(wait)['rate_examples']:
        rate=float(r['monthly_percentage'])/100
        n=r['first_qualifying_month']-1
        require(40000*(1+rate)**(n-1)*rate<4000<=40000*(1+rate)**n*rate,'first qualifying month')
    mix=read(fetch,'moving_size','03c327a22f44f123ead73e7aa65f6a95d49ee27d8391df8c64c992cf8b1f9657',(248,331))
    selection=read(fetch,'moving_policy','d03172942966e3df02f1f949dc9a86deeadb40a332bb693c7dac567512bc85f8',(91,112))
    require(all(mix[key][h]['sol']==selection[key][h]['sol']for key in mix for h in ('year','full')),'benchmark')
    return dict(mix=mix,selection=selection)
