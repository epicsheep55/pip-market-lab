"""Explain the largest observed common-entry difference from raw hourly lows and the later orders.
Post hoc attribution only. No market assumptions are changed or optimized."""
import sys,csv,struct,json,hashlib,io
from decimal import Decimal as D,ROUND_FLOOR,ROUND_CEILING
from pathlib import Path
from datetime import datetime,timedelta
from collections import defaultdict,Counter
X=Path(__file__).resolve().parent
ROOT=X.parents[1]
def h(raw):return hashlib.sha256(raw).hexdigest()
def read(f,expected):
    assert f==f.resolve()and f.is_file()and f.is_relative_to(ROOT)
    raw=f.read_bytes()
    assert h(raw)==expected
    return raw
def raw_ku():
    r=read(ROOT/'venue_public/ZEC.csv','d78232fa74b13cefe7b028fb905dea2855fb393af4f0abb463f557b0d1b75ace')
    return {int(k['epoch']):[D(k[f])for f in ('open','high','low','close')]for k in csv.DictReader(io.StringIO(r.decode('ascii')))}
def raw_bi():
    f=ROOT/'inputs'
    info=json.loads(read(f/'majors.json','1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32'))
    data=read(f/'majors.bin','7f0daa28f075b9fd1d5baba316e68fe18fdf85448f1616b408bcf50882d8c614')
    st=struct.Struct('<7d')
    p=info['symbols'].index('ZECUSDT')*info['hours']*st.size
    return {info['start']+3600*j:[D(str(t))for t in st.unpack_from(data,p+j*st.size)[:4]]for j in range(info['hours'])}
def dt(stamp):return int(datetime.fromisoformat(stamp).timestamp())
def audit(account):
    out={}
    opening='2025-10-08T19:00Z'
    trigger='2025-10-10T21:00Z'
    deadline='2025-10-12T19:00Z'
    for name,bars in [('kucoin',raw_ku()),('binance',raw_bi())]:
        r=account[name]
        assert r['entry']==opening and r['symbol']=='ZEC'
        buy=(bars[dt(opening)][0]*D('1.001')).quantize(D('.001'),rounding=ROUND_CEILING)
        assert D(r['buy'])==buy
        level=buy*D('.85')
        tested=list(range(dt(opening),dt(deadline),3600))
        assert len(tested)==96 and min((bars[t][2],t)for t in tested)[1]==dt(trigger)
        crossed=[t for t in tested if bars[t][2]<=level]
        assert (crossed and crossed[0]==dt(trigger))if name=='binance'else not crossed
        sale=dt(deadline)if not crossed else crossed[0]
        raw=min(level,bars[sale][0])if crossed else bars[sale][0]
        px=(raw*D('.999')).quantize(D('.001'),rounding=ROUND_FLOOR)
        assert D(r['sell'])==px and dt(r['exit'])==sale
        assert r['reason']==('stop'if crossed else'time')
        assert D(r['net'])==D(r['units'])*(px*D('.999')-buy*D('1.001'))
        out[name]=dict(entry=opening,adjusted=buy,stop=level,trigger=trigger,ohlc=bars[dt(trigger)],
          count_hours_to_exit=(sale-dt(opening))//3600,low_minus_stop=bars[dt(trigger)][2]-level,
          exit=r['exit'],how=r['reason'],modeled_price=px,units=r['units'],gain=r['net'])
    return out
def calculate():
    receipt=json.loads(read(X/'Receipt.json','74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9'))
    data=read(X/'Sales.csv',receipt['files']['Sales.csv'])
    accounts=defaultdict(dict)
    for r in csv.DictReader(io.StringIO(data.decode('ascii'))):
        key=r['window'],r['signal'],r['execution'],r['mode'],r['micro']
        k=r['decision'],r['symbol']
        assert k not in accounts[key]
        accounts[key][k]=r
    assert len(accounts)==32
    date=('2025-10-08T18:00Z','ZEC')
    spread=[]
    for k,a in sorted(accounts.items()):
        win,signal,exec1,mode,m=k
        if exec1!='kucoin':continue
        b=accounts[win,signal,'binance',mode,m]
        changes=Counter()
        amounts=Counter()
        by_entry=[]
        for t in sorted(a.keys()|b.keys()):
            l,r=a.get(t),b.get(t)
            why='only_binance'if not l else'only_kucoin'if not r else'reason'if l['reason']!=r['reason']else'clock'if l['exit']!=r['exit']else'quantity'if D(l['units'])!=D(r['units'])else'same'
            changes[why]+=1
            delta=D((r or {}).get('net',0))-D((l or {}).get('net',0))
            amounts[why]+=delta
            if l and r:by_entry.append((abs(delta),t,delta))
        biggest=max(by_entry)
        if win=='full'and mode=='continuation':
            assert biggest[1]==date
            assert a[date]['reason']=='time'and b[date]['reason']=='stop'
            if m=='0':assert changes['reason']==1
        shift=sum(D(r['net'])for r in b.values())-sum(D(r['net'])for r in a.values())
        assert shift==sum(amounts.values())
        spread.append(dict(window=win,signal=signal,mode=mode,micro=m,combined=shift,
            groups=changes,delta=amounts,largest_common=biggest[1],effect=biggest[2]))
    episode={}
    raw={}
    for name in ['kucoin','binance']:
        sets=[accounts['full',name,name,mode,'0']for mode in ('daily','continuation')]
        raw[name]=sets[1][date]
        clip=lambda data:{k:v for k,v in data.items()if date[0]<=k[0]<='2025-10-12T19:00Z'}
        later=lambda data:min(k for k in data if k[0]>'2025-10-12T19:00Z')
        truncated=[clip(rows)for rows in sets]
        assert later(sets[0])==later(sets[1])
        assert all(r['exit']<='2025-10-12T19:00Z'for rows in truncated for r in rows.values())
        assert all(max(r['exit']for k,r in rows.items()if k<date)<date[0]for rows in sets)
        path=lambda rows:sum(D(r['net'])for r in rows.values())
        total=path(sets[1])-path(sets[0])
        change=path(truncated[1])-path(truncated[0])
        episode[name]=dict(daily=path(truncated[0]),longer=path(truncated[1]),effect=change,
            full_change=total,rest=total-change,next_same_entry=later(sets[0]),
            daily_trades=len(truncated[0]),longer_trades=len(truncated[1]))
    total=episode['kucoin']['full_change']-episode['binance']['full_change']
    swing=episode['kucoin']['effect']-episode['binance']['effect']
    return dict(script=h(Path(__file__).read_bytes()),ledger=receipt['files']['Sales.csv'],hour=audit(raw),episode=episode,
        largest_common=spread,swing=swing,total=total,share_pct=100*swing/total)
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12)
    mode,=sys.argv[1:]
    assert mode in ('save','verify')
    out=calculate()
    payload=(json.dumps(out,default=str,sort_keys=True,indent=2)+'\n').encode()
    file=X/'Stop.json'
    if mode=='save':
        with file.open('xb')as stream:stream.write(payload)
    assert file.read_bytes()==payload
    print(h(payload),out['episode'],out['swing'],out['total'],out['share_pct'])
