"""Independent checks of the PIP-173 daily public archive and its collection clock."""
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from collections import namedtuple
from pathlib import Path
from hashlib import sha256
import csv
import json
import sys

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
LAB = LEAD.parent.parent
SOURCE = LAB/'three_places'
DESIGN = '7c3831741b5e8d58118f4bc4a5eea9b7eef4b17f8f3da381580f396c70abc1ab'
CRITIC = 'a921231f9c25a3ef4f801216973e7136f642cea9a96a9622993aee78741cd470'
MANIFEST = 'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8'
SYMBOLS = tuple('ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split())
D = timedelta(days=1)
DAY = 86_400_000
EPOCH = date(1970,1,1)
START = date(2019,11,1)
END = date(2026,12,1)
WINDOWS = {'earlier':(date(2020,1,1),date(2024,1,1)),'later':(date(2024,1,1),END)}
Bar = namedtuple('Bar','o h l c')

def need(x, message='Mismatch'):
    if not x:
        raise ValueError(message)

def read(path,digest=None):
    need(path==path.resolve() and path.is_relative_to(LAB))
    data=path.read_bytes()
    if digest:
        need(sha256(data).hexdigest()==digest,path.name)
    return data

def h(path):
    return sha256(read(path)).hexdigest()

def save(name,obj):
    need(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    target=HERE/name
    need(target.resolve()==target and target.parent==HERE)
    data=(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    if not target.exists():
        with target.open('xb') as f:
            f.write(data)
    need(read(target)==data,'Original retained. Reproduction failed.')
    return h(target)

def days(start,end):
    return (date.fromordinal(i) for i in range(start.toordinal(),end.toordinal()))

def ms(day):
    return (day-EPOCH).days*DAY

def tick(text):
    amount=Decimal(text)*100_000_000
    need(amount.is_finite() and amount>0 and amount==int(amount),'invalid tick')
    return int(amount)

def parse(prices,support):
    p=csv.reader(prices.splitlines())
    s=csv.reader(support.splitlines())
    need(next(p)==['date','open','high','low','close'] and next(s)==['open_ms','volume','close_ms','trades'])
    table={}
    for k,r,u in zip(days(START,END),p,s,strict=True):
        need(r[0]==str(k) and len(r)==5 and len(u)==4 and k not in table,'price calendar')
        need(int(u[0])==ms(k) and int(u[2])==ms(k+D)-1,'bar clock')
        need(Decimal(u[1]).is_finite() and Decimal(u[1])>0 and int(u[3])>0,'inactive bar')
        b=Bar(*map(tick,r[1:]))
        need(b.l<=min(b.o,b.c)<=max(b.o,b.c)<=b.h,'OHLC')
        table[k]=b
    return table

def utc(text):
    return datetime.strptime(text,'%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)

def load():
    read(HERE/'Plan.md',CRITIC)
    read(LEAD/'Plan.md',DESIGN)
    m=json.loads(read(SOURCE/'Source.json',MANIFEST))
    files={key:read(SOURCE/key,digest).decode('utf-8') for key,digest in m['sources'].items()}
    freeze=json.loads(files['Freeze.json'])
    need(freeze['sha256']==m['sources']['Plan.md'])
    frozen=datetime.fromisoformat(freeze['frozen_utc'])
    requests=json.loads(files['Requests.json'])
    queried=[]
    for name,request in zip(SYMBOLS,requests,strict=True):
        need(request['symbol']==name+'USDT' and request['interval']=='1d' and request['timeZone']=='UTC')
        cursor=ms(START)
        for part in request['parts']:
            t=utc(part['queried_utc'])
            need(t>frozen and int(t.timestamp()*1000)>part['endTime'],'query clock')
            need(part['startTime']==cursor and 0<part['count']==part['limit']<=1000)
            cursor+=part['count']*DAY
            need(cursor==part['endTime']+1)
            queried.append(t)
        need(cursor==ms(END))
    table={s:parse(files['prices/'+s+'.csv'],files['support/'+s+'.csv']) for s in SYMBOLS}
    need(sum(map(len,table.values()))==m['price_rows']==31_044)
    need(len(list(days(START,END)))==m['calendar_days']==2587)
    ref=json.loads(files['Reference.json'])['market']
    min_by_symbol={}
    for name,entry in zip(SYMBOLS,ref,strict=True):
        need(entry['symbol']==name+'USDT' and utc(entry['asof'])>max(queried))
        f,=entry['notional']
        need(f['applyMinToMarket'] and Decimal(f['minNotional'])>Decimal('0.62'))
        min_by_symbol[name+'USDT']=f['minNotional']
    need(min_by_symbol==m['minimum'] and len(ref)==m['count_over_ticket'])
    receipt=dict(lead=DESIGN,critic=CRITIC,manifest=MANIFEST,method=h(HERE/'panel.py'),
                 first_day=str(START),last_day=str(END-D),calendar_days=m['calendar_days'],
                 price_rows=m['price_rows'],records=len(files),public_requests=len(queried),
                 original_design=frozen.isoformat(),first_query=min(queried).isoformat(),
                 last_query=max(queried).isoformat(),minima=min_by_symbol)
    return table,receipt

if __name__=='__main__':
    _,proof=load()
    print(save('Source.json',proof))
