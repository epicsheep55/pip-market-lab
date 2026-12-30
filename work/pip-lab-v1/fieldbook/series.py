"""Read only sealed aggregate studies. Publish no identifiers from the scanner or wallet."""
import csv,datetime,hashlib,io,json,math,re,sys
from pathlib import Path
from collections import defaultdict,Counter
FOLDER=Path(__file__).resolve().parent
LAB=FOLDER.parent
PROJECT=LAB.parents[1]
TEAM=LAB/'teams'
DEST=PROJECT/'outputs/Pip-Checks'
INPUTS={}
START=8_000_000
COSTS=('standard','stress','sale15','lower')
STUDIES={'original':('hold_extension',('majors','solana')),'previous':('extension_history/results',('earlier','legacy')),
    'transfer':('extension_transfer/results',('upper','next'))}
TITLE={'majors':'Broad market','solana':'Solana-linked','earlier':'2018 group','legacy':'2020 group','next':'Next seven','upper':'Top seven'}
def require(ok,why='bad data'):
    if not ok:raise ValueError(str(why))
def sha(x):return hashlib.sha256(x).hexdigest()
def get(p,expected=None):
    require(p.resolve()==p and p.is_relative_to(PROJECT)and p.is_file()and 0<p.stat().st_size<55_000_000,p.name)
    b=p.read_bytes()
    name=p.relative_to(PROJECT).as_posix()
    digest=sha(b)
    require((expected is None or digest==expected)and INPUTS.setdefault(name,digest)==digest,name)
    return b
def load(p,expected=None):return json.loads(get(p,expected))
def dump(v):return (json.dumps(v,allow_nan=False,sort_keys=True,ensure_ascii=True,separators=(',',':'))+'\n').encode('ascii')
def rows(p):
    return list(csv.DictReader(io.StringIO(get(p).decode('ascii'),newline=''),strict=True))
def number(v):return int(v)if v!=''else None
def utc(t):return datetime.datetime.fromtimestamp(t,datetime.UTC).strftime('%Y-%m-%d %H:%M')
def tidy_month(s):
    start=datetime.date.fromisoformat(s+'-01')
    return start.strftime('%b %Y')
def period(r):
    end=datetime.date.fromisoformat(r['end']+'-01')-datetime.timedelta(days=1)
    return tidy_month(r['start'])+' – '+end.strftime('%b %Y')
def pairsym(x):
    require(re.fullmatch(r'[A-Z0-9]{1,11}USD[CT]',x),x)
    return x
def trade(t):
    decision,enter,exit=map(int,(t['decision'],t['entry'],t['exit']))
    require(decision<enter<=exit and t['reason']in('time','stop')and exit-enter==int(t['duration'])*3600,'execution order')
    amounts=[int(t[k])for k in ('stake','paid','received','raw','net','friction','cash','extensions')]
    principal,paid,received,gross,net,cost,cash,rolls=amounts
    require(420000<=principal<=620000 and paid>=principal and cash>=0 and rolls>=0 and gross-cost==net==received-paid,'cash flow')
    return [decision,pairsym(t['symbol']),enter,exit,t['reason'],*amounts]
def case(r,sales,scenario):
    net,closed,paid,received,cash=[number(r[k])for k in ('net','closed_net','paid','received','cash')]
    count,extensions,fees=int(r['sales']),int(r['extensions']),int(r['friction'])
    require(len(sales)==count and sum(t[9]for t in sales)==closed and sum(t[10]for t in sales)==fees and sum(t[6]for t in sales)==paid and sum(t[7]for t in sales)==received,'sales totals')
    balance=START
    previous=0
    for t in sales:
        require(t[0]>previous,'concurrency')
        balance+=t[9]
        require(balance==t[11],'net')
        previous=t[3]
    require(closed==received-paid and balance==START+closed,'sum')
    gap=None
    if net is None:
        name=pairsym(r['open_symbol'])
        first,missing,stake=[int(r[k])for k in ('open_entry','unpriced_at','open_stake')]
        require(previous<first<missing and cash+stake+dict(standard=3100,stress=6200,sale15=3100,lower=310)[scenario]==balance,'open')
        gap=dict(symbol=name,entry=first,missing=missing,stake=stake,committed=balance-cash)
    else:
        require(cash==balance and net==closed and not r['unpriced_at'],'end')
    require(extensions==sum(t[12]for t in sales)+int(r.get('open_extensions')or 0),'rolls')
    return dict(net=net,closed=closed,paid=paid,received=received,cash=cash,fees=fees,gross=int(r['raw']),wins=int(r['wins']),
        sales=count,rolls=extensions,tail=int(r['draw']),stops=int(r['stops']),disjoint=int(r['disjoint']),gap=gap,ledger=sales)
def groupdata(name):
    sub,groups=STUDIES[name]
    folder=TEAM/sub
    def table(kind):return [r for r in rows(folder/(kind+'.csv'))if r['window']=='full']
    primary=table('cases');hold=table('passive');all_trades=table('trades');check=table('comparisons')
    require(len(primary)==72 and len(hold)==16 and len(check)==2)
    idx={(r['group'],r['scenario'],r['rule'],r['omitted']):r for r in primary}
    require(len(idx)==72)
    ledgers=defaultdict(list)
    for t in all_trades:
        key=t['group'],t['scenario'],t['rule'],t['omitted']
        require(key in idx)
        ledgers[key].append(trade(t))
    data=[]
    for group in groups:
        label=next(r for r in check if r['group']==group)
        record=idx[group,'standard','renew','']
        omits=sorted(set(r['omitted']for r in primary if r['group']==group and r['omitted']))
        require(len(omits)==7 and label['passes']in('True','False'))
        item=dict(id=group,name=TITLE[group],source=name,period=period(record),start=record['start'],end=record['end'],full_criteria=label['passes']=='True',costs={})
        for c in COSTS:
            def pick(k,s=''):
                sel=group,c,k,s
                r=idx[sel]
                require(period(r)==item['period'])
                return case(r,ledgers[sel],c)
            fixed=pick('fixed');renew=pick('renew')
            alternatives=[]
            for s in omits:
                trial=pick('renew',s)
                alternatives.append(dict(pair=pairsym(s),sales=trial['sales'],net=trial['net']))
            refs={}
            for r in hold:
                if r['group']!=group or r['scenario']!=c:continue
                sym=r['symbol']
                if sym:pairsym(sym)
                k='first'if r['reference']=='first'else'benchmark'
                require(k not in refs and r['reference']in('first','btc','sol'))
                refs[k]=dict(pair=sym,net=number(r['net']),missing=number(r['missing_hours']))
            require(set(refs)=={'first','benchmark'})
            if c=='standard':
                require(renew['net']==number(label['net'])and fixed['net']==number(label['fixed_net'])and int(label['sales'])==renew['sales'])
                require(refs['first']['net']==number(label['first_hold']))
            item['costs'][c]=dict(fixed=fixed,renew=renew,omits=alternatives,**refs)
        data.append(item)
    return data
def scenarios():
    data=load(TEAM/'exit_costs/grid.json')
    require(len(data)==48 and len({r['id']for r in data})==48)
    out=[]
    for r in data:
        require(r['schedule']in ('standard','stress') and r['size']in (165,170) and r['setup']in ('asset','both','asset_then_bridge','reuse'))
        require(r['plan']in(420000,620000,820000)and r['principal']<=r['plan'])
        require(set(r['failures'])<={'strict85','screen95','return95'})
        v={k:r[k]for k in ('id','setup','plan','principal','entry_rent','exit_rent','fee','failures','impact','size','schedule')}
        be=r['break_even']
        v['target']=None if r['failures']else be['held']['price']
        v['receive']=None if r['failures']else be['held']['minimum_micro']
        require(v['target']is None or v['target']>1_000_000)
        out.append(v)
    return out
if __name__=='__main__':
    for name in sys.argv[1:]:
        for x in groupdata(name):print(x['id'],x['period'],x['costs']['standard']['renew']['net'])
    print('fees',len(scenarios()))
