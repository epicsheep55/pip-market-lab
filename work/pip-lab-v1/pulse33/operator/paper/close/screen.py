"""Reconcile public top-share lists offline. Original instrument order is retained."""
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime,timezone
from hashlib import sha256
from collections import Counter
import runpy,json,re,sys
HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[2]
RULES=runpy.run_path(str(PULSE/'dataset/mover_types/classify.py'))
PRIOR=runpy.run_path(str(PULSE/'dataset/app_types/audit.py'))
DAYS=('gainers','losers')
def need(b,msg):
    if not b:raise ValueError(msg)

def confirmed():
    nas=RULES['bound'](RULES['US']/'inputs/nasdaq.txt').decode().splitlines()
    records=RULES['index'](json.loads(x) for x in RULES['bound'](RULES['US']/'rows.jsonl').splitlines())
    merged=RULES['index'](json.loads(RULES['bound'](RULES['LAB']/'world33/operator/Listings.json'))['rows'])
    listing={}
    for (venue,s),rec in records.items():
        if venue!='XNAS':continue
        raw=nas[rec['line']-1].split('|')
        if raw[3]!='N' or raw[6:]!=['N','N']:continue
        need(raw[:2]==[s,rec['name']] and raw[4]==rec['financial_status'],'Issuer mismatch')
        ref=merged.get((venue,s))
        if not ref:continue
        need(all(ref[key]==rec[key]for key in ('issuer_id','name','venue','symbol','kind')),'Market mismatch')
        cls=rec['subtype']
        if cls=='adr' and 'American Depositary Shares'in rec['name']:cls='ADS'
        listing[s]=dict(name=rec['name'],kind=cls,status=raw[4],source_line=rec['line'])
    return listing

def check_price(row,prior,side):
    need(isinstance(row,dict) and set(row)=={'symbol','price','percent_change'},'Market fields')
    sign=1 if side=='gainers'else -1
    for k in ('price','percent_change'):
        need(type(row[k])is str and re.fullmatch(r'-?\d+(?:\.\d+)?',row[k]) and len(row[k])<=24,'Number')
    need(type(row['symbol'])is str and re.fullmatch(r'[A-Z0-9.-]{1,12}',row['symbol']),'Bad symbol')
    price,pct=D(row['price']),D(row['percent_change'])
    need(price>0 and 0<sign*pct and pct>-100,'Price or direction')
    need(prior is None or sign*pct<=sign*prior,'Source order')
    return pct

def classify(panel,scope='full'):
    need(panel['market']=='stocks'and panel['orders']==0 and panel['research_only']is True,'Study')
    now=datetime.fromisoformat(panel['asof_utc']).astimezone(timezone.utc)
    need(now.strftime('%Y-%m-%d')=='2026-12-30','Wrong day')
    if scope=='post':
        need(now.hour>=20 and panel['source']=='Alpaca Trading API, paper server, get_market_movers','Wrong period')
    us=confirmed()
    hands=set()
    result=dict(research_only=True,orders=0,asof_utc=panel['asof_utc'])
    for side in DAYS:
        prior=None
        eligible=[];excluded=[];unknown=[]
        need(1<=len(panel[side])<=50,'Wrong size')
        for n,r in enumerate(panel[side],1):
            sym=r['symbol']
            need(sym not in hands,'Duplicate listing')
            hands.add(sym)
            prior=check_price(r,prior,side)
            info=us.get(sym)
            if info and info['kind']in ('common','ordinary','ADS'):
                eligible.append(dict(position=n,**r,**info))
            elif info and info['kind']in ('right','warrant','unit','preferred','etf'):
                excluded.append(dict(symbol=sym,position=n,kind=info['kind']))
            elif sym in RULES['PAIRS']:
                excluded.append(dict(symbol=sym,position=n,kind='warrant form, exact class unverified'))
            else:unknown.append(dict(symbol=sym,position=n,kind=info.get('kind')if info else None))
            if len(eligible)==5:break
        result[side]=dict(first_five=eligible,excluded=excluded,unresolved=unknown,prefix=n)
    return result

def verify():
    a=json.loads(PRIOR['APP'].read_bytes())
    need(PRIOR['validate'](a)and sha256(PRIOR['APP'].read_bytes()).hexdigest()==PRIOR['PIN'],'Earlier screen')
    before=classify(a)
    old=json.loads((PULSE/'dataset/app_types/Classification.json').read_bytes())
    for s in DAYS:need([r['symbol']for r in before[s]['first_five']]==old[s]['top_five'],'Prior classes')
    return before
def post():
    before=verify()
    raw=(HERE/'Movers.json').read_bytes()
    b=json.loads(raw)
    after=classify(b,'post')
    both={}
    for s in DAYS:
        need(after[s]['prefix']==len(b[s]),'Retain through fifth verified share')
        old={r['symbol']:r for r in before[s]['first_five']}
        for item in after[s]['first_five']:
            symbol=item['symbol']
            if symbol not in old:continue
            earlier=old[symbol]
            both[symbol]=dict(intraday_price=earlier['price'],later_price=item['price'],
                change_between_quotes_pct=format((D(item['price'])/D(earlier['price'])-1)*100,'.2f'))
    return dict(before=before,post=after,shared_leaders=both,orders=0,targets=0,
        main_hash=sha256(raw).hexdigest(),intraday_hash=PRIOR['PIN'])
if __name__=='__main__':
    need(sys.argv[1:] in (['first'],['post']),'Choose a saved sample')
    print(json.dumps(verify()if sys.argv[1]=='first'else post(),sort_keys=True,allow_nan=False,indent=2))
