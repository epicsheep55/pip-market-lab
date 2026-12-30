"""Verified public candle input. Values are integer ticks of 0.00000001 USDT."""
from pathlib import Path
from datetime import datetime,timezone,date,timedelta
from decimal import Decimal
from hashlib import sha256
from collections import namedtuple
import csv, io, json
HOME=Path(__file__).resolve().parent
PLAN='b77e24a5fe446f04fa0a41beba1391f1912fb0221c21f582e38577bc1267042c'
NAMES='ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
DAY=timedelta(days=1)
EPOCH=date(1970,1,1)
START=date(2019,11,1)
END=date(2026,12,1)
Bar=namedtuple('Bar','o h l c')
DATES=[START+i*DAY for i in range((END-START).days)]
def must(ok,reason):
    if not ok:raise ValueError(reason)
def digest(b):return sha256(b).hexdigest()
def save(name,data,mode):
    p=HOME/name
    must(p.parent==HOME and p.resolve()==p,'bad target')
    blob=data if isinstance(data,bytes)else (json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf8')
    if mode=='save'and not p.exists():
        with p.open('xb')as f:f.write(blob)
    must(p.read_bytes()==blob,'mismatch '+name)
    return digest(blob)
def table(rows):
    raw=io.StringIO()
    out=csv.DictWriter(raw,list(rows[0]),lineterminator='\n')
    out.writeheader()
    out.writerows(rows)
    return raw.getvalue().encode()
def ticks(x):
    v=Decimal(x)*100000000
    must(v>0 and v==int(v),'nonpositive or truncated price')
    return int(v)
def read(mode):
    receipt={}
    def get(name):
        p=HOME/name
        must(p.resolve()==p and p.is_relative_to(HOME),'bad source')
        raw=p.read_bytes()
        receipt[name]=digest(raw)
        return raw.decode('utf8')
    get('Plan.md')
    freeze=json.loads(get('Freeze.json'))
    must(receipt['Plan.md']==freeze['sha256']==PLAN,'plan changed')
    req=json.loads(get('Requests.json'))
    must(len(req)==len(NAMES),'bad request set')
    px={}
    for nm,rec in zip(NAMES,req):
        must(rec['symbol']==nm+'USDT'and rec['timeZone']=='UTC'and rec['interval']=='1d','scope')
        cursor=(START-EPOCH).days*86400000
        for q in rec['parts']:
            must(q['startTime']==cursor and q['count']==q['limit']and q['count']<=1000,'time')
            cursor+=q['count']*86400000
            must(cursor==q['endTime']+1,'wrong end')
            now=datetime.strptime(q['queried_utc'],'%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)
            must(now>datetime.fromisoformat(freeze['frozen_utc']),'before plan')
        must(cursor==(END-EPOCH).days*86400000,'calendar')
        a=csv.reader(get('prices/'+nm+'.csv').splitlines())
        b=csv.reader(get('support/'+nm+'.csv').splitlines())
        must(next(a)==['date','open','high','low','close']and next(b)==['open_ms','volume','close_ms','trades'],'header')
        px[nm]={}
        for d,(stamp,o,h,l,c),(ms,v,end,nt) in zip(DATES,a,b,strict=True):
            must(stamp==str(d)and int(ms)==(d-EPOCH).days*86400000 and int(end)==int(ms)+86399999 and Decimal(v)>0 and int(nt)>0,'bad day '+nm+stamp)
            bar=Bar(*(ticks(x)for x in(o,h,l,c)))
            must(bar.l<=bar.o<=bar.h and bar.l<=bar.c<=bar.h,'invalid bar')
            px[nm][d]=bar
    ref=json.loads(get('Reference.json'))['market']
    must([m['symbol']for m in ref]==[s+'USDT'for s in NAMES],'reference tickers')
    venue={m['symbol']:m['notional'][0]['minNotional'] for m in ref}
    meta=dict(sources=receipt,calendar_days=len(DATES),price_rows=sum(map(len,px.values())),minimum=venue,
              count_over_ticket=sum(Decimal(x)>Decimal('0.62')for x in venue.values()))
    return px,save('Source.json',meta,mode)
if __name__=='__main__':
    import sys
    print(read(sys.argv[1])[1])
