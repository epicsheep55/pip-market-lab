"""Compare separate 12-month funding against a single continuous economic path."""
import sys,io,json,hashlib,datetime,csv,itertools
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
from source import digest,require,load
from replica import PERIODS,Book,MONTH,ORDER,Tape,shift,date,D,START
from audit import checkpin
CUT='bd46354ff310828e62b2f9fad2bb82da2e3efd848b147e8365e96fb62b87f06b'
AUX='dd2c4c1022860d6046bc420bc90423ab29da354578c89f3270167d08c15f9a3e'
MAIN='f38d33981a1144ebcebd391d2ab17ca26e6f2ed860908728918cdd10da7c6af2'

def stable(folder,name,d):
    raw=(folder/name).read_bytes()
    require(digest(raw)==d,'changed '+name)
    return raw
def encode(d):return (json.dumps(d,indent=2,sort_keys=True,default=str)+'\n').encode('ascii')
def record(name,raw,save):
    f=HERE/name
    require(f.parent==HERE and f.resolve()==f,'File')
    if save and not f.exists():
        with f.open('xb') as out:out.write(raw)
    require(f.read_bytes()==raw,'changed '+name)
    return digest(raw)
def calendar():
    spans=[shift(date(2020,1,1),k) for k in range(67)]
    require(spans[-1]==date(2025,7,1) and len(set(spans))==67,'spans')
    return {x.strftime('%Y-%m'):(x.year,x.month,12)for x in spans}
def fresh_seal():
    return {'original':CUT,'calculation':MAIN,'rolling':AUX,'method':digest((BASE.parent/'Followup.md').read_bytes()),
            'fresh_script':digest(Path(__file__).read_bytes()),'calendar':calendar()}
def pin():
    checkpin(MAIN)
    require(not (HERE/'Seal.json').exists(),'existing')
    info=fresh_seal()
    info['time']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    print('fresh',record('Seal.json',encode(info),True))
def data(name):
    with (BASE/name).open(encoding='ascii',newline='') as f:
        yield from csv.DictReader(f)
def historical(name):
    d={}
    for row in data(name):
        s=row['span']
        if len(s)!=4 or not s.isdigit() or row['policy'] not in ('Gate','Mix','Index'):continue
        k=(s+'-01',row['policy'],row['cost'],row['mode'])
        row['span']=k[0]
        d.setdefault(k,[]).append(row)
    require(len(d)==72,'Expected 72 matches')
    return d
def as_text(rows):return [{k:str(v)for k,v in r.items()}for r in rows]

def score(seal,mode):
    require(mode in ('save','check'),'mode')
    save=mode=='save'
    indata=stable(HERE,'Seal.json',seal)
    current=fresh_seal()
    current['time']=json.loads(indata)['time']
    require(encode(current)==indata,'Changed input receipt')
    checkpin(MAIN)
    prev=json.loads(stable(BASE,'Receipt.json',CUT))
    aux=json.loads(stable(BASE,'Calendar.json',AUX))
    stable(BASE,'Rolling.csv',aux['rolling'])
    for f,h in prev['results'].items():stable(BASE,f,h)
    tests={'Months.csv':historical('Months.csv'),'Orders.csv':historical('Orders.csv')}
    refs={(r['start'],r['policy'],r['mode']):r for r in data('Rolling.csv')}
    tape=Tape(*load(prev['equity']))
    spans=calendar()
    PERIODS.update(spans)
    stats={'fresh_seal':seal,'matched_january':0,'cases':0,'months':0,'orders':0,'errors':[],'outputs':{}}
    results=[]
    mi=io.StringIO()
    oi=io.StringIO()
    mw,ow=(csv.DictWriter(f,cols,lineterminator='\n')for f,cols in [(mi,MONTH),(oi,ORDER)])
    mw.writeheader()
    ow.writeheader()
    for case in itertools.product(spans,('Gate','Mix','Index'),('Base','Stress'),('Keep','Draw')):
        x=Book(case)
        ok=x.run(tape)
        stats['cases']+=1
        if case[0].endswith('-01'):
            require(as_text(x.months)==tests['Months.csv'][case] and as_text(x.orders)==tests['Orders.csv'][case],'January differs')
            stats['matched_january']+=1
        mw.writerows(x.months)
        ow.writerows(x.orders)
        stats['months']+=len(x.months)
        stats['orders']+=len(x.orders)
        if not ok:
            stats['errors'].append(x.fail)
            continue
        row=dict(zip(('start','policy','cost','mode'),case))
        s=x.months
        n=s[-1]['economic']-START
        row.update(last=s[-1]['month'],fresh_net=n,initial=START,meets=int(n>=48000),
                   paid=x.paid,cash=x.cash,full_months=sum(a['due']==4000 for a in s),fees=x.fees,
                   continuing_start='',continuing_net='',continuing_meets='')
        if case[2]=='Base':
            ref=refs[case[0],case[1],case[3]]
            row.update(continuing_start=D(ref['opening']),continuing_net=D(ref['growth']),continuing_meets=ref['full'])
        results.append(row)
    require(stats['matched_january']==72 and stats['cases']==804,'coverage')
    if not stats['errors']:require(stats['months']==9648,'month count')
    si=io.StringIO()
    w=csv.DictWriter(si,list(results[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(results)
    for path,stream in [('Months.csv',mi),('Orders.csv',oi),('Impact.csv',si)]:
        stats['outputs'][path]=record(path,stream.getvalue().encode('ascii'),save)
    print('receipt',record('Receipt.json',encode(stats),save),stats['cases'],stats['months'],stats['orders'],len(stats['errors']))
    for a,b,c in itertools.product(('Gate','Mix','Index'),('Base','Stress'),('Keep','Draw')):
        rr=[v for v in results if (v['policy'],v['cost'],v['mode'])==(a,b,c)]
        top=max(rr,key=lambda t:t['fresh_net'])
        low=min(rr,key=lambda t:t['fresh_net'])
        print(a,b,c,'hit',sum(t['meets']for t in rr),'max',top['start'],round(top['fresh_net'],2),'min',low['start'],round(low['fresh_net'],2),
            'paid',max(r['full_months']for r in rr), 'losses',sum(r['fresh_net']<0 for r in rr))
        for r in rr:
            if r['continuing_meets']=='1' or r['meets']:
                print(' •'.encode('ascii','ignore').decode(),r['start'],*[str(round(r[k],2)) if r[k]!='' else ''for k in ('fresh_net','continuing_start','continuing_net')])

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated,'Python 3.12 -B -I -S')
    if sys.argv[1:]==['seal']:pin()
    elif len(sys.argv)==3:score(*sys.argv[1:])
    else:raise ValueError('Method or digest required')
