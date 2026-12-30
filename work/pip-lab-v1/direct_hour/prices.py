"""Fixed public pool identity and raw minimum comparisons. No account or network access."""
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime,format_datetime
from decimal import Decimal as D
from hashlib import sha256
import json,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
IDENT=HERE.parents[1]/'pip-leap/architecture/depth/public-identities.json'
DIGEST='4645a5fef55cf1b390c4f6b3ca3086a0546e040f6983146e4e405bd74a67e890'
T0=int(datetime(2026,12,28,3,53,tzinfo=timezone.utc).timestamp())*1000
ASSETS=('JUP','RAY','PYTH','WSOL')
INPUT=620000
BPS=75
UINT=(1<<64)-1
SIZE_LIMIT=32768
class Invalid(ValueError):pass
def must(v,reason='shape'):
    if not v:raise Invalid(reason)
def raw_json(b,market=False):
    def unique(rows):
        out=dict(rows)
        must(len(out)==len(rows))
        return out
    def forbidden(n):raise Invalid('shape')
    return json.loads(b.decode('utf8'),object_pairs_hook=unique,parse_float=D if market else forbidden,parse_constant=forbidden)
def positive(n):return type(n)is int and 0<n<=UINT
def amount(s,zero=False):
    must(type(s)is str and re.fullmatch(r'0|[1-9][0-9]{0,19}',s)and int(s)<=UINT and (zero or s!='0'),'units')
    return int(s)
def identity():
    must(IDENT.resolve()==IDENT)
    b=IDENT.read_bytes()
    must(sha256(b).hexdigest()==DIGEST)
    z=raw_json(b)
    mints={v:k for k,v in z['mints'].items()}
    pools={k:o['pool']for k,o in z['groups'].items()}
    must(len(mints)==len(z['mints'])==5 and set(mints)==set(ASSETS)|{'USDC'})
    must(len(set(pools.values()))==len(pools)==7)
    must(all(re.fullmatch(r'[a-km-zA-HJ-NP-Z1-9]{32,44}',x)for x in list(mints.values())+list(pools.values())))
    return mints,pools
def clock(k):
    must(type(k)is int and 0<=k<20)
    return T0+k*3600000
def order(k):
    clock(k)
    i=(k//2)%4
    return ASSETS[i:]+ASSETS[:i]
def encode(o):
    return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')
def date_ms(dates,ages,before,after):
    must(len(dates)==1 and type(dates[0])is str and len(dates[0])==29,'clock')
    try:
        ts=parsedate_to_datetime(dates[0])
        must(ts.tzinfo==timezone.utc and format_datetime(ts,usegmt=True)==dates[0],'clock')
        at=int(ts.timestamp())*1000
    except Exception:raise Invalid('clock')from None
    must(ages in ([],['0'])and 0<=after-before<=5500 and before-5000<=at<=after+1000 and after-at<=8000,'clock')
    return at
def legs(label,reverse,route):
    names=[label,'USDC'] if route=='direct'else [label,'WSOL','USDC']
    must(route in ('direct','bridge')and (route=='direct'or label!='WSOL'))
    mints,pools=identity()
    steps=[(mints[a],mints[b],pools[a+'-'+b])for a,b in zip(names,names[1:])]
    return steps if reverse else [(b,a,c)for a,b,c in steps[::-1]]
def parse(data,label,rev,qty):
    must(label in ASSETS and type(rev)is bool and positive(qty))
    must(len(data)<=SIZE_LIMIT)
    try:obj=raw_json(data,True)
    except Exception:raise Invalid('shape')from None
    must(type(obj)is dict and type(obj.get('success'))is bool)
    if not obj['success']:
        msg=' '.join(str(obj.get(k,''))[:200] for k in ('msg','message','error','code')).lower()
        if any(x in msg for x in ('rate','limit','block','denied','forbidden','banned','quota','auth','captcha','restricted','403','429','payment','not available in')):raise Invalid('denied')
        raise Invalid('no_offer')
    must(set(obj)<=set(('id','version','success','data')))
    d=obj.get('data')
    must(type(d)is dict)
    keys={'swapType','inputMint','outputMint','inputAmount','actualInputAmount','outputAmount',
          'otherAmountThreshold','slippageBps','priceImpactPct','routePlan','referrerAmount'}
    must(set(d)==keys and d['swapType']=='BaseIn')
    must(type(d['slippageBps'])is int and d['slippageBps']==BPS and d['referrerAmount']=='0','terms')
    must(amount(d['inputAmount'])==amount(d['actualInputAmount'])==qty,'quantity')
    m=identity()[0];pair=(m[label],m['USDC'])if rev else(m['USDC'],m[label])
    must((d['inputMint'],d['outputMint'])==pair,'asset')
    out=amount(d['outputAmount']);low=amount(d['otherAmountThreshold'])
    must(low==out*(10000-BPS)//10000,'minimum')
    p=d['priceImpactPct']
    must(type(p) in (int,D) and 0<=p<=1,'impact')
    hops=d['routePlan']
    must(type(hops)is list and 1<=len(hops)<=2,'other_path')
    route='direct' if len(hops)==1 else 'bridge'
    must(route=='direct'or label!='WSOL','other_path')
    keys={'inputMint','outputMint','poolId','feeMint','feeAmount','feeRate','lastPoolPriceX64','remainingAccounts'}
    for row,(a,b,c) in zip(hops,legs(label,rev,route)):
        must(type(row)is dict and set(row)==keys)
        must(row['inputMint']==a and row['outputMint']==b,'other_path')
        must(row['poolId']==c,'other_pool')
        must(row['feeMint']in(a,b)and type(row['feeRate'])in(int,D) and 0<=row['feeRate']<10000,'fee')
        amount(row['feeAmount'],True)
    return dict(path=route,expected=out,minimum=low)
FAILURES=('terms','units','shape','clock','asset','impact','minimum','quantity','fee','other_path','other_pool',
          'denied','no_offer','transport','http','unpriced','timeout','stopped','overrun')
def quote_valid(row):
    must(type(row)is dict and 'status'in row)
    status=row['status']
    saved={'status','in_qty','sent','got'}
    if status=='ok':
        must(set(row)==saved|{'server','path','expected','minimum'})
        must(row['path'] in ('direct','bridge')and positive(row['in_qty'])and positive(row['expected'])
             and positive(row['minimum'])and row['minimum']==row['expected']*(10000-BPS)//10000)
        must(positive(row['server']) and row['server']%1000==0 and row['sent']-5000<=row['server']<=row['got']+1000
             and row['got']-row['server']<=8000 and 0<=row['got']-row['sent']<=5500)
    elif status in ('unpriced','stopped','overrun'):
        must(set(row)=={'status'})
    else:
        must(status in FAILURES and set(row)==saved and positive(row['in_qty']))
    if 'sent'in row:must(positive(row['sent']) and positive(row['got']) and row['got']>=row['sent'])
    return status=='ok'
def measure(first,reverse,later):
    if first is None:return 'start_missing'
    if not quote_valid(first):return 'buy_'+first['status']
    if reverse is None:return 'immediate_missing'
    if not quote_valid(reverse):return 'immediate_'+reverse['status']
    if first['path']!=reverse['path']:return 'immediate_route_change'
    if first['in_qty']!=INPUT or reverse['in_qty']!=first['minimum']:return 'immediate_wrong_amount'
    if not 0<=reverse['got']-first['got']<=20000:return 'immediate_clock'
    if later is None:return 'later_missing'
    if not quote_valid(later):return 'later_'+later['status']
    if later['path']!=first['path']:return 'later_route_change'
    if later['in_qty']!=first['minimum']:return 'later_wrong_amount'
    if not 3510000<=later['got']-first['got']<=3690000:return 'later_clock'
    return first['path']
# Units of 1e-11 USD make the $61.29 SOL fee multiplication integral.
USD=10**11
CENTS=10**9
MICRO=100000
BASE=INPUT*MICRO
DEPOSIT=754475
SCENARIOS={'reference':(50000,1000),'low':(5000,1000),'high':(100000,1000),'stress':(100000,995)}
def bounds(now,late,case,accounts):
    must(positive(now)and positive(late)and case in SCENARIOS and type(accounts)is int and 0<=accounts<=2)
    fees,rate=SCENARIOS[case]
    network=fees*6129
    opening=BASE+network+DEPOSIT*accounts*6129
    def net(amount):return amount*rate*100-network
    here=net(now);there=net(late)
    cap80=opening<=80*CENTS
    cap82=opening<=82*CENTS
    floor=(here-network)*100>=95*BASE
    strict=min(97*BASE-100*network,100*here)>85*opening
    return dict(initial=here-opening,later=there-opening,difference=there-here,cap80=cap80,cap82=cap82,
                floor95=floor,opening85=strict,illustrative=cap80 and floor and strict,
                threshold=(opening+network)//(rate*100)+1)
