"""Independent calendar, original file and stop check with exact decimal arithmetic."""
from datetime import datetime,timezone,timedelta
from decimal import Decimal as D,localcontext
from pathlib import Path
import csv,hashlib,zipfile,io,json
HERE=Path(__file__).resolve().parent
def read(p,expected):
    assert p.is_file()and p.resolve()==p
    b=p.read_bytes()
    assert hashlib.sha256(b).hexdigest()==expected
    return json.loads(b)
def key(day):
    stamp=datetime.fromisoformat(day+'T18:00:00+00:00')
    return int(stamp.timestamp())
def lines(s,man):
    tape={}
    for f in (q for q in man if q['symbol']==s+'USDT'):
        base=HERE.parents[2]/'pip-eight-evidence/macro-archive' if s=='BTC' else HERE.parent/'archive'
        file=base/f['file']
        assert file.parent==base and file.resolve()==file and hashlib.sha256(file.read_bytes()).hexdigest()==f['sha256']
        with zipfile.ZipFile(file)as z:
            assert z.testzip()is None
            rows=csv.reader(io.TextIOWrapper(z.open(file.stem+'.csv'),encoding='ascii'))
            for r in rows:
                stamp=int(r[0])//(10**6 if len(r[0])==16 else 1000)
                assert stamp%3600==0 and stamp not in tape
                tape[stamp]=[D(v)for v in r[1:6]+r[7:9]]
    assert len(tape)==18264
    return tape
def fixed(vals):
    a=[v*10**8 for v in vals]
    assert all(x==int(x) for x in a)
    return list(map(int,a))
def recheck():
    assert __debug__
    meta=read(HERE.parent/'manifest.json','761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078')
    stored=read(HERE/'Close.json','4ba8115f80f00aec172190a17f8304d42ef58f6f30d4acc9e9ff1b956840aaf5')['periods']
    ixs=[key('2024-08-01')+86400*j for j in range(729)]
    assert [r['t']for r in stored]==ixs and ixs[-1]==key('2026-07-30')
    anchors={};current={t:[] for t in ixs};unfiltered={t:[]for t in ixs}
    count=stops=0
    for symbol in ('BTC','ETH','BNB','XRP','SOL','TAO','ZEC'):
        tape=lines(symbol,meta['sources'])
        keys=sorted(tape)
        assert all(j-i==3600 for i,j in zip(keys,keys[1:]))
        offset=keys.index(ixs[0])
        for j,example in enumerate(stored):
            at=ixs[j];loc=offset+j*24
            assert keys[loc]==at
            before=[tape[t]for t in keys[loc-24:loc]]
            after=[tape[t]for t in keys[loc+1:loc+26]]
            assert len(before)==24 and len(after)==25
            op,cl=before[0][0],before[-1][3]
            high,low=max(r[1]for r in before),min(r[2]for r in before)
            volume,money,n=(sum(x[k]for x in before)for k in (4,5,6))
            assert example['h'][symbol]==fixed([op,high,low,cl,volume,money])+[n]
            first=after[0][0];end=after[-1][0]
            early=next((k for k,x in enumerate(after[:-1])if x[2]/first<=D('.85')),None)
            sale=after[early][2]if early is not None else end
            assert example['f'][symbol]==fixed([first,end,sale])+[early]
            avg=money/volume
            limits={'TAO':(5000000,22000,'-.03','.25','.11'),'ZEC':(7500000,20000,'-.0375','.15','.065')}
            turnover,trades,risk,width,rise=limits.get(symbol,(25000000,50000,'-.04','.14','.06'))
            change=cl/op-1
            if symbol=='BTC':anchors[at]=change
            passed=(anchors[at]>=D(risk) and (high-low)/avg<=D(width) and money>=turnover and n>=trades
                and change>0 and high>low and (cl-low)/(high-low)>=D('.55') and cl>avg and cl/low-1<=D(rise))
            if passed:current[at].append((-change,symbol))
            unfiltered[at].append((-change,symbol))
            count+=1;stops+=int(early is not None)
        del tape
    for r,t in zip(stored,ixs):
        assert r['selection']==(min(current[t])[1]if current[t]else None)
        assert r['unfiltered']==min(unfiltered[t])[1]
    return dict(hours=meta['hourly_bars'],files=len(meta['sources']),clocks=len(ixs),symbols=count,early=stops,
                selected=sum(bool(z)for z in current.values()))
if __name__=='__main__':
    with localcontext(prec=64):print(recheck())
