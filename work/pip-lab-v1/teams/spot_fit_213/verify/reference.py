"""PIP-213. Recompute archived USDT references without the study implementation."""
from fractions import Fraction as R
from datetime import UTC, datetime
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
from sys import version,version_info

assert version_info[:2] == (3,12)
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
COINS = 'BNB BTC ETH SOL TAO XRP ZEC'.split()
PAIRS = [symbol + 'USDT' for symbol in COINS]
FIELDS = ['field/0.json','field/1.json']
HIST = 'teams/price_room/Sales.csv'
RULES = 'three_places/Reference.json'
FREEZE = 'teams/affordable_path/Freeze.json'
BARE = R(62,100)
HAIRCUT = R(999,1000)

def sha(path):
    return sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_bytes(),parse_float=str)

def encode(d):
    return json.dumps(d,indent=2,sort_keys=True,ensure_ascii=False)+'\n'

def decimal(q,digits=12):
    sign='-' if q<0 else ''
    whole,fract=divmod(abs(q)*10**digits//1,10**digits)
    return f'{sign}{whole}.{fract:0{digits}d}'

def saved(path, obj, mode):
    if mode == 'save':
        with path.open('x',encoding='utf8',newline='\n') as f:
            f.write(encode(obj))
    elif mode == 'check':
        assert path.read_bytes()==encode(obj).encode('utf8'),path
    else:
        raise ValueError('use save or check')
    print(path.name,sha(path))

def calculate():
    previous=read(LAB/FREEZE)['sha256']
    for path in [*FIELDS,HIST,RULES]:
        assert sha(LAB/path)==previous[path]
    measured={}
    for path in FIELDS:
        ref=read(LAB/path)
        assert not ref['halt'] and all(a['status']==200 for a in ref['attempts'])
        observed=datetime.fromtimestamp(float(ref['receipt']),UTC).isoformat()
        minima={key:ref['min'][key] for key in PAIRS}
        assert all(R(n)==5 for n in minima.values())
        measured[path]={'utc':observed,'minimum':minima}
    detailed={}
    for row in read(LAB/RULES)['market']:
        if row['symbol'] not in PAIRS:
            continue
        rule,=row['notional']
        assert rule['applyMinToMarket'] and R(rule['minNotional'])==5 and rule['avgPriceMins']==5
        lot,=row['size']
        detailed[row['symbol']]={'step':lot['stepSize'],'base_min':lot['minQty']}
    assert set(detailed)=={'BNBUSDT','BTCUSDT','ETHUSDT','XRPUSDT'}
    groups={}
    with (LAB/HIST).open(encoding='utf8',newline='') as f:
        sales=list(csv.DictReader(f))
    for period in ('validation','later'):
        counts=Counter()
        stops=0
        exits=[]
        gain=0
        previous=-1
        for row in sales:
            if row['key']!='majors|11|'+period:
                continue
            symbol=row['symbol']
            assert symbol in PAIRS and R(row['principal']) == 620000
            entry=int(row['entry'])
            sale=int(row['sale'])
            assert entry>previous and entry==int(row['decision'])+3600 and entry<=sale<=entry+86400
            previous=sale
            counts[symbol]+=1
            price=R(float.fromhex(row['entry_hex']))
            open_price=R(float.fromhex(row['sale_open_hex']))
            assert price>0 and open_price>0
            if row['reason']=='stop':
                position=min(R(85,100),open_price/price)
                stops+=1
            else:
                assert row['reason']=='time' and sale==entry+86400
                position=open_price/price
            assert abs(position-R(float.fromhex(row['ratio_hex'])))<R(1,10**14)
            gross=BARE*HAIRCUT*position
            assert BARE<5 and gross<5
            net=gross*HAIRCUT*10**6//1 - 620000
            assert net==int(row['base_10'])
            gain+=net-620
            exits.append(gross)
        assert len(exits)==124 and set(counts)==set(PAIRS)
        groups[period]={'counts':dict(counts),'stops':stops,'min_gross_USDT':decimal(min(exits)),
                        'max_gross_USDT':decimal(max(exits)),'cash_change_millionths':gain,
                        'under_later_floor_buys':sum(counts.values()),'under_later_floor_sales':len(exits)}
    return {'later_Binance_fields':measured,'known_lot_steps':detailed,'archived_schedule':groups,
            'display':'Gross marks truncated to 12 places. USDT parity is illustrative.',
            'sha256':{s:sha(LAB/s) for s in [*FIELDS,HIST,RULES,FREEZE]},
            'script':sha(Path(__file__)),'python':version.split()[0]}

if __name__=='__main__':
    from sys import argv
    saved(HERE/'Baseline.json',calculate(),argv[1])

