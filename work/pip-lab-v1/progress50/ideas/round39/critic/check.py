"""PIP-365. Independent seven-coin opportunity and matched-mean audit."""
from collections import Counter
from decimal import Decimal,localcontext
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv,json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PRICER=ROOT/'ideas/round37/critic/accounts.py'
CODE='f869293b472abbb7e051d58b767b82db404effe2c90216d0b05ccf3f5a1baf18'
PICKS='25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993'
assert sha256(PRICER.read_bytes()).hexdigest()==CODE
prior=runpy.run_path(str(PRICER))
lib=prior['lib']
verified,START,END,NAMES,FEEDS,MAX,MIN,iso,Withheld,money,table=(
    lib[k] for k in ('verified','START','END','NAMES','FEEDS','MAX','MIN','iso','Withheld','money','table'))
FIELDS='feed micro decision symbol status entry exit reason units buy sell debit credit net gross'.split()
VALUE=FIELDS[5:]
KEY='feed micro decision symbol'.split()
TOTALS='window feed micro eligible winner_ok no_peer matched peer_orders positive tie negative winner_mean peer_mean difference'.split()
FEES=(0,200)
assert MAX==min(F('.62'),F(8,10)) and MIN==F('.42')


def save(name,raw,create):
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
    return sha256(raw).hexdigest()


def report(name,data,create):
    return save(name,(json.dumps(data,indent=2)+'\n').encode('ascii'),create)


def csvfile(name,rows,columns,create):
    buf=StringIO(newline='')
    out=csv.DictWriter(buf,fieldnames=columns,lineterminator='\n')
    out.writeheader()
    for row in rows:
        assert set(row)==set(columns)
        out.writerow({k:money(v) for k,v in row.items()})
    pin=save(name,buf.getvalue().encode('ascii'),create)
    print(name,len(rows),pin)
    return pin


def eligible(d,s,end):
    return bool(s) and d+25<end


def calendar():
    choices={f:{} for f in FEEDS}
    slots=range(START['full'],END,6)
    assert len(slots)==1948 and len(range(START['restart'],END,6))==488
    for d,r in zip(slots,table(ROOT/'source/Picks.csv',PICKS),strict=True):
        assert iso(d)==r['decision']
        for f in FEEDS:
            s=r[f]
            assert s in ('',*NAMES)
            if eligible(d,s,END):
                choices[f][d]=s
    return choices


def path(feed,m,d,s,tape,rule):
    row=dict(feed=feed,micro=m,decision=iso(d),symbol=s,**dict.fromkeys(VALUE,''))
    try:
        status,record,x=prior['price'](tape,rule,s,d,m,MAX)
    except Withheld as err:
        row['status']='unresolved' if err.debit else 'missing'
        if err.debit:
            row['debit']=err.debit
            row['entry']=iso(d+1)
        return row
    row['status']=status
    if status=='ok':
        assert record.pop('cap')==MAX
        assert record['entry']==iso(d+1) and record['exit']==iso(x) and d+1<=x<=d+25
        assert record['reason']==('time' if x==d+25 else 'stop')
        q,b,sale=(record[k] for k in ('units','buy','sell'))
        charge=F(m,10**6)
        assert q%rule['step']==0 and b%rule['tick']==sale%rule['tick']==0
        assert MAX>=record['debit']==q*b*F('1.001')+charge
        assert MAX<record['debit']+b*rule['step']*F('1.001')
        assert record['credit']==q*sale*F('.999')-charge
        assert record['credit']-record['debit']==record['net']<=record['gross']
        row.update(record)
    else:
        assert status in ('close','open') and record is x is None
    return row


def reconstruct(choices):
    rawrules=lib['sealed']('teams/quantity_hold/Rules.json')
    assert set(rawrules)==set(NAMES)
    rules={s:{k:F(v) for k,v in vals.items()} for s,vals in rawrules.items()}
    records={}
    for f in FEEDS:
        for s,raw in lib['prices'](f):
            lib['Market'](raw)
            # Price every coin at each qualifying decision before consulting
            # the original winner or comparing any returns.
            tape={(s,t):(F(bar[0]),F(bar[2]),F(bar[3])) for t,bar in raw.items()}
            del raw
            for d in choices[f]:
                for m in FEES:
                    key=f,m,d,s
                    assert key not in records
                    records[key]=path(f,m,d,s,tape,rules[s])
            del tape
    return records


def matched(winner,rows):
    assert set(rows)==set(NAMES) and winner in NAMES
    if any(r['status'] in ('missing','unresolved') for r in rows.values()):
        raise ValueError('withheld due to incomplete opportunity')
    if rows[winner]['status']!='ok':
        return None
    peers=[F(r['net']) for k,r in rows.items() if k!=winner and r['status']=='ok']
    if not peers:
        return None
    return F(rows[winner]['net']),sum(peers,F(0))/len(peers),len(peers)


def average(samples):
    assert samples
    n=len(samples)
    win=sum((x for x,_,_ in samples),F(0))/n
    peer=sum((x for _,x,_ in samples),F(0))/n
    diff=sum((a-b for a,b,_ in samples),F(0))/n
    assert win-peer==diff
    return win,peer,diff


def display(x):
    with localcontext() as context:
        context.prec=50
        return format(Decimal(x.numerator)/Decimal(x.denominator),'.15f')


def aggregate(choices,records):
    totals=[]
    exact=[]
    for w,start in START.items():
        for f in FEEDS:
            for m in FEES:
                selections={d:s for d,s in choices[f].items() if d>=start}
                winner_ok=0
                samples=[]
                for d,s in selections.items():
                    rows={k:records[f,m,d,k] for k in NAMES}
                    sample=matched(s,rows)
                    winner_ok+=int(rows[s]['status']=='ok')
                    if sample is not None:
                        samples.append(sample)
                win,peer,diff=average(samples)
                tag=dict(window=w,feed=f,micro=m)
                total=dict(tag,eligible=len(selections),winner_ok=winner_ok,no_peer=winner_ok-len(samples),
                    matched=len(samples),peer_orders=sum(k for _,_,k in samples),
                    positive=sum(a>b for a,b,_ in samples),tie=sum(a==b for a,b,_ in samples),
                    negative=sum(a<b for a,b,_ in samples),
                    winner_mean=display(win),peer_mean=display(peer),difference=display(diff))
                assert total['matched']==total['positive']+total['tie']+total['negative']
                totals.append(total)
                exact.append(dict(tag,winner_mean=str(win),peer_mean=str(peer),difference=str(diff)))
                print(w,f,m,len(samples),display(win),display(peer),display(diff))
    return totals,exact


def synthetic():
    assert not eligible(5,'BTC',30) and eligible(5,'BTC',31) and not eligible(5,'',31)
    rule={k:F(v) for k,v in dict(minimum='.001',maximum=100,step='.001',tick='.01',
                              quote_min='.1',min_funds='.1',quote_max=100).items()}
    def trial(m=0,overrides=None):
        bars={('BTC',t):(F(100),)*3 for t in range(-1,26)}
        for t,v in (overrides or {}).items():
            if v is None:
                del bars['BTC',t]
            else:
                bars['BTC',t]=tuple(map(F,v))
        return path('kucoin',m,0,'BTC',bars,rule)
    q=trial()
    assert q['units']==F('.006') and q['buy']==F('100.10') and q['sell']==F('99.90')
    assert q['net']==F('-.0024') and q['debit']==F('.6012006') and q['gross']==0
    assert trial(200)['net']==F('-.0028')
    assert trial(0,{25:(100,70,90)})==q
    assert trial(0,{1:(100,'85.085',100)})['sell']==F('84.99')
    assert trial(0,{6:(80,70,75),7:None})['sell']==F('79.92')
    for h,status in ((-1,'close'),(1,'open')):
        r=trial(0,{h:(350,350,350)})
        assert r['status']==status and all(r[k]=='' for k in VALUE)
    for h in (-1,1,5,25):
        r=trial(0,{h:None})
        assert r['status']==('missing' if h<=1 else 'unresolved')
        assert r['debit']==('' if h<=1 else q['debit'])
    def make(entries):
        return {s:dict(status='ok' if s in entries else 'close',net=entries.get(s,'')) for s in NAMES}
    assert matched('BTC',make({'BTC':'0'})) is None
    assert matched('BTC',make({'ETH':'1'})) is None
    sample1=matched('BTC',make(dict(BTC='1',SOL='2')))
    sample2=matched('SOL',make(dict(SOL='2',BTC='-1',XRP='-3',ZEC='1')))
    assert sample1==(1,2,1) and sample2==(2,-1,3)
    assert average([sample1,sample2])==(F('1.5'),F('.5'),F(1))
    exact=matched('BNB',make(dict(BNB='.01',BTC='.07',ETH='-.02',ZEC='0')))
    assert exact==(F('.01'),F(1,60),3)
    for status in ('missing','unresolved'):
        bad=make(dict(BNB='.01',BTC='.07'))
        bad['TAO']['status']=status
        try:
            matched('BNB',bad)
        except ValueError:
            pass
        else:
            raise AssertionError('Missing peer silently skipped')
    print('Daily limits, marks, stops, failed orders, missing cases, peer exclusion and equal date weights passed')


def freeze(plan,create):
    verified(HERE.parent/'Plan.md',plan)
    doc=dict(plan=plan,program=sha256(Path(__file__).read_bytes()).hexdigest(),
             pricer=CODE,picks=PICKS,raw=lib['PINS'],fees=FEES,starts=START,end=END,
             names=NAMES,cap=money(MAX),fields=[FIELDS,TOTALS])
    return report('Frozen.json',doc,create)


def run(create,plan,seal,lead):
    assert freeze(plan,False)==seal
    verified(HERE.parent/'Freeze.json',lead)
    choices=calendar()
    keys=sorted((f,m,d,s) for f in FEEDS for m in FEES for d in choices[f] for s in NAMES)
    if create:
        records=reconstruct(choices)
    else:
        receipt=json.loads((HERE/'Receipt.json').read_bytes())
        records={key:row for key,row in zip(keys,table(HERE/'Terms.csv',receipt['files']['Terms.csv']),strict=True)}
    assert set(keys)==set(records)
    for key in keys:
        f,m,d,s=key
        row=records[key]
        assert (row['feed'],int(row['micro']),row['decision'],row['symbol'])==(f,m,iso(d),s)
        assert row['status'] in ('ok','close','open','missing','unresolved')
        if row['status']=='ok':
            assert row['entry']==iso(d+1) and row['entry']<=row['exit']<=iso(d+25)
            assert row['reason']==('time' if row['exit']==iso(d+25) else 'stop')
            assert F(row['credit'])-F(row['debit'])==F(row['net'])<=F(row['gross'])
        elif row['status'] in ('close','open'):
            assert not any(row[k] for k in VALUE)
    counts=Counter(records[k]['status'] for k in keys)
    termspin=csvfile('Terms.csv',[records[k] for k in keys],FIELDS,create)
    if counts['unresolved'] or counts['missing']:
        report('Withheld.json',dict(terms=termspin,statuses=counts),create)
        raise ValueError('Incomplete opportunities. See Terms.csv and Withheld.json.')
    totals,exact=aggregate(choices,records)
    summary=csvfile('Summary.csv',totals,TOTALS,create)
    receipt=dict(files={'Terms.csv':termspin,'Summary.csv':summary},
                 sizes={'Terms.csv':len(records),'Summary.csv':len(totals)},
                 inputs=dict(lead=lead,seal=seal),statuses=counts,exact=exact,
                 usage='Hypothetical stand-alone orders. Six-hour reviews overlap. Restart is a suffix.')
    print('Receipt.json',report('Receipt.json',receipt,create),dict(counts))


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','score','verify')
    synthetic()
    if action=='seal':
        print('Frozen.json',freeze(args[0],True))
    elif action!='test':
        run(action=='score',*args)
