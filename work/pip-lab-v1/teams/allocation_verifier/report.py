"""Independent PIP-241 release. Read only the permitted portfolio sources."""
import sys,csv,io,json,datetime,statistics,hashlib,math
from fractions import Fraction
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import ROOT,LAB,DATA,CASH,MONTH,ZERO,D,SOURCE,TEAMS,RULES,BASE,OMIT,TARIFF,insist,same,checksum,archive,decisions,replay

FREEZE=ROOT/'Seal.json'
OUT=ROOT/'scored'

def sources():
    src=[LAB/'multi_asset'/f for f in ('Source.md','Interface.md','Portfolio.md')]+list(RULES.values())+[ROOT/f for f in ('model.py','report.py','Method.md','checks.py','Synthetic.json')]
    return {p.relative_to(LAB).as_posix():checksum(p) for p in src}

def encode(d):
    return (json.dumps(d,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+'\n').encode('ascii')

def write(p,b):
    insist(p.resolve()==p and p.parent in (ROOT,OUT),'path')
    if not p.exists():
        with p.open('xb') as stream:stream.write(b)
    insist(p.read_bytes()==b,'changed '+str(p.name))
    return checksum(p)

def shown(k,x):
    if isinstance(x,D):return format(x,'.18f' if k in ('weight','drawdown','ratio') else '.12f')
    return x

def rows(data):
    fh=io.StringIO()
    it=iter(data)
    head=next(it)
    cols=list(head)
    w=csv.DictWriter(fh,fieldnames=cols,lineterminator='\n')
    w.writeheader()
    def row(item):
        insist(list(item)==cols)
        w.writerow({k:shown(k,v) for k,v in item.items()})
    row(head)
    for row0 in it:row(row0)
    return fh.getvalue().encode('ascii')

def table(tag,records):
    return write(OUT/(tag+'.csv'),rows(records))

def seal():
    insist(not FREEZE.exists() and not OUT.exists())
    doc={'frozen':datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'input_sha256':SOURCE,'path':'multi_asset/Adjusted.csv',
         'teams':list(TEAMS),'source_hashes':sources(),'version':sys.version.split(' ')[0]}
    print('sealed',write(FREEZE,encode(doc)))

def assets_diagnostics(market):
    clip=[(day,row) for key,days in market.items() if key>='2016-01' for day,row in days]
    for sym in ['GOOGL','NVDA']:
        top=D.from_float(clip[0][1][sym])
        first=top
        peak=bottom=top_day=clip[0][0]
        dd=ZERO
        for day,prices in clip:
            px=D.from_float(prices[sym])
            if px>top:
                top=px
                top_day=day
            if dd<(top-px)/top:
                dd=(top-px)/top
                peak,bottom=top_day,day
        yield dict(symbol=sym,from_day=clip[0][0],through_day=clip[-1][0],ratio=px/first,drawdown=dd,peak_day=peak,trough_day=bottom)

def limit(market):
    dates=[d for d in market if d>='2015-12']
    px=[Fraction.from_float(market[d][-1][1]['SPY']) for d in dates]
    for i in range(len(px)-12):
        best=40000*math.prod(max(Fraction(1),q/p) for p,q in zip(px[i:i+12],px[i+1:i+13]))
        yield dict(start=dates[i+1],end=dates[i+12],max_cash=D(best.numerator)/best.denominator,meets=int(best>=88000))

def summary_months(records):
    for a,b in ((0,12),(0,60),(60,126),(0,126)):
        part=records[a:b]
        net=sum(x['net']for x in part)
        yield dict(start=part[0]['month'],end=part[-1]['month'],months=b-a,
            opening=part[0]['opening'],closing=part[-1]['closing'],paid=sum(x['paid']for x in part),
            net=net,average=net/(b-a),gain_months=sum(x['net']>0 for x in part),
            loss_months=sum(x['net']<0 for x in part),best_month=max(x['net'] for x in part),
            worst_month=min(x['net'] for x in part),fees=sum(x['fees']for x in part),
            closures=sum(x['closures']for x in part),goal_months=sum(x['net']>=MONTH for x in part),
            full_payouts=sum(x['paid']==MONTH for x in part))

def rolling(records):
    for i in range(115):
        part=records[i:i+12]
        yield dict(start=part[0]['month'],end=part[-1]['month'],net=sum(x['net'] for x in part),
                   paid=sum(x['paid'] for x in part),opening=part[0]['opening'],closing=part[-1]['closing'])

def yearly(rows):
    pairs={(a['start'],a['cost'],a['mode']):a['net'] for a in rows if a['strategy']=='spy'}
    for strategy in BASE:
        for cost in TARIFF:
            for mode in ('retain','pay'):
                group=[x for x in rows if x['strategy']==strategy and x['cost']==cost and x['mode']==mode]
                for span in ('rolling','January'):
                    g=group if span=='rolling' else [a for a in group if a['start'].endswith('-01')]
                    insist(len(g)==(115 if span=='rolling' else 10))
                    best=max(g,key=lambda x:x['net'])
                    worst=min(g,key=lambda x:x['net'])
                    ahead=lambda x:x['net']>pairs[x['start'],cost,mode]
                    hit=lambda x:x['net']>=12*MONTH
                    yield dict(strategy=strategy,cost=cost,mode=mode,span=span,years=len(g),
                               median=statistics.median(x['net']for x in g),best=best['net'],
                               best_start=best['start'],worst=worst['net'],worst_start=worst['start'],
                               losses=sum(x['net']<0 for x in g),wins_over_spy=sum(map(ahead,g)),
                               target=sum(map(hit,g)),both=sum(hit(x) and ahead(x)for x in g),
                               full_cash_years=sum(x['full_payouts']==12 for x in g),
                               max_paid=max(x['paid']for x in g),max_closures=max(x['closures']for x in g))

def run(pin):
    insist(checksum(FREEZE)==pin,'seal')
    insist(json.loads(FREEZE.read_bytes())['source_hashes']==sources(),'changed source')
    m=archive()
    data=decisions(m)
    insist(len(data)==126)
    accounts=[]; starts=[]; months=[]; spans=[]; over=[]; omitted=[]; targets=[]; profits=[]
    if not OUT.exists():OUT.mkdir()
    for key,prices,goals in data:
        for name in BASE+OMIT:
            for s,w in sorted(goals[name].items()):
                targets.append(dict(strategy=name,month=key,symbol=s,weight=w))
    for name in BASE+OMIT:
        for cost in TARIFF:
            for mode in ('retain','pay'):
                if name in OMIT and (cost=='lower' or mode=='pay'): continue
                group=dict(strategy=name,cost=cost,mode=mode)
                summary,by_month,contrib=replay(data,name,cost,mode)
                accounts.append(group|summary)
                months.extend(group|row for row in by_month)
                spans.extend(group|row for row in summary_months(by_month))
                over.extend(group|row for row in rolling(by_month))
                profits.extend(group|dict(asset=k,net=v) for k,v in sorted(contrib.items()))
                if name in OMIT:continue
                if cost=='standard' and mode=='retain':
                    top=sorted(((-gain,s)for s,gain in contrib.items() if gain>0))
                    if top:
                        delta,s=top[0]
                        alt,_,_=replay(data,name,cost,mode,s)
                        omitted.append(group|dict(symbol=s,contribution=-delta,base=summary['net'],after=alt['net']))
                for i in range(115):
                    summary,_,_=replay(data[i:i+12],name,cost,mode)
                    starts.append(group|summary)
    insist(len(accounts)==96 and len(starts)==9660 and len(months)==12096)
    artifacts={}
    for t,book in [('Targets',targets),('Months',months),('Accounts',accounts),('Starts',starts),
                   ('Periods',spans),('Rolling',over),('ComponentDrop',omitted),('Attribution',profits),
                   ('CalendarSummary',list(yearly(starts))),('Hindsight',list(limit(m))),('Assets',list(assets_diagnostics(m)))]:
        artifacts[t+'.csv']={'rows':len(book),'sha256':table(t,book)}
    insist(checksum(FREEZE)==pin and json.loads(FREEZE.read_bytes())['source_hashes']==sources() and checksum(DATA)==SOURCE)
    print('scored',write(ROOT/'Evidence.json',encode(dict(source=SOURCE,seal=pin,files=artifacts))))
    print('continuous',len(accounts),'fresh',len(starts),'months',len(months))

if __name__=='__main__':
    insist(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12))
    if sys.argv[1:]==['seal']:seal()
    elif len(sys.argv)==3 and sys.argv[1]=='run':run(sys.argv[2])
    else:raise ValueError('expected seal or run plus digest')
