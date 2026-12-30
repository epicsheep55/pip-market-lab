"""One manually requested public snapshot. Never run on import."""
from decimal import Decimal
from hashlib import sha256
import http.client
import json
from pathlib import Path
import re
import ssl
import sys
import time

BASE=Path(__file__).resolve().parent
MARKETS=('BTC-USD','ETH-USD','SOL-USD')
HOST='www.bitstamp.net'
LIMIT=4*1024*1024
FIRST_SHA='bd6ac051626b9c621053cbe5e9c9911e5a82808c3400d9fa27f8ee9678dcb4bb'


def require(condition,code):
    if not condition:
        raise ValueError(code)


def positive(x):
    require(type(x) is str and re.fullmatch(r'(?:0|[1-9]\d{0,14})(?:\.\d{1,18})?',x,re.ASCII)
            and Decimal(x)>0,'positive_decimal')
    return Decimal(x)


def fieldset(items):
    obj={}
    for key,val in items:
        require(key not in obj,'duplicate_field')
        obj[key]=val
    return obj


def invalid(x):
    raise ValueError('not_finite')


def decode(body):
    return json.loads(body.decode('utf8'),object_pairs_hook=fieldset,parse_constant=invalid,
                      parse_float=Decimal)


def pick(markets):
    require(type(markets) is list,'markets')
    result={}
    for market in MARKETS:
        symbol=market.replace('-','').lower()
        rows=[v for v in markets if type(v) is dict and v.get('market_symbol')==symbol]
        require(len(rows)==1,'market_match')
        row=rows[0]
        result[market]={key:row.get(key) for key in (
            'market_symbol','name','market_type','base_currency','counter_currency','base_decimals',
            'counter_decimals','minimum_order_value','minimum_order_amount','trading','instant_and_market_orders',
            'maximum_order_amount','maximum_order_value','matching','tick_size')}
        require(row.get('market_type')=='SPOT' and row.get('name')==market.replace('-','/')
                and row.get('base_currency')==market[:3] and row.get('counter_currency')=='USD','market_identity')
        require(all(v is None or type(v) in (str,int) for v in result[market].values()),'rule_type')
    return result


def parse_book(data,market,seen_ns):
    # The public grouped schema binds the market by endpoint. An unexpected
    # field (including a contradictory market tag) is not a known receipt.
    require(market in MARKETS and type(data) is dict and
            set(data)=={'timestamp','microtimestamp','bids','asks'},'book_schema')
    for key in ('timestamp','microtimestamp'):
        require(type(data.get(key)) is str and data[key].isascii() and data[key].isdigit(),'timestamp')
    source_us=int(data['microtimestamp'])
    require(source_us>0 and source_us//10**6==int(data['timestamp']),'clock_disagreement')
    point=dict(market=market,seen_ms=seen_ns//10**6,source_ms=source_us//1000)
    for side in ('bid','ask'):
        levels=data.get(side+'s')
        require(type(levels) is list and levels,'missing_levels')
        last=None
        for level in levels:
            require(type(level) is list and len(level)==2,'grouped_pair')
            price=positive(level[0])
            positive(level[1])
            if last is not None:
                require((price<last if side=='bid' else price>last),'level_order')
            last=price
        point[side],point[side+'_size']=levels[0]
    require(positive(point['bid'])<positive(point['ask']),'crossed')
    return dict(point=point,source_us=source_us,source_seconds=int(data['timestamp']),
                age_ns=seen_ns-source_us*1000)


def get(path, receipt):
    conn=http.client.HTTPSConnection(HOST,timeout=10,context=ssl.create_default_context())
    receipt.update(path=path,start_ns=time.time_ns())
    begin=time.monotonic_ns()
    try:
        conn.request('GET',path,headers={'Accept':'application/json','Connection':'close'})
        response=conn.getresponse()
        receipt.update(status=response.status,date=response.getheader('Date'),age=response.getheader('Age'))
        require(response.status==200,'http_status')
        require(response.getheader('Content-Type','').split(';')[0].strip()=='application/json','not_json')
        body=response.read(LIMIT+1)
        receipt.update(seen_ns=time.time_ns(),elapsed_ns=time.monotonic_ns()-begin,
                       bytes=len(body),sha256=sha256(body).hexdigest())
        require(0<len(body)<=LIMIT,'body_length')
        length=response.getheader('Content-Length')
        require(length is None or length==str(len(body)),'short_body')
        require(receipt['seen_ns']>=receipt['start_ns'],'clock_backwards')
        return decode(body)
    finally:
        conn.close()


def collect(which):
    require(which in ('First','Second'),'visit')
    require(time.time_ns()<1798650540*10**9,'after_freeze')
    if which=='Second':
        first=(BASE/'FirstBook.json').read_bytes()
        require(sha256(first).hexdigest()==FIRST_SHA,'first_changed')
        earlier=json.loads(first)
        require(earlier['status']=='complete' and earlier['visit']=='First','incomplete_first')
        require(30*10**9<=time.time_ns()-earlier['finished_ns']<=3600*10**9,'outside_window')
    record=dict(venue='Bitstamp',visit=which,research_only=True,orders=0,started_ns=time.time_ns(),
                status='pending',books=[],rules_receipt={})
    with (BASE/(which+'Book.json')).open('x',encoding='utf8',newline='\n') as out:
        try:
            record['rules']=pick(get('/api/v2/markets/',record['rules_receipt']))
            for market in MARKETS:
                require(time.time_ns()<1798650540*10**9,'after_freeze')
                symbol=market.replace('-','').lower()
                row={'market':market,'receipt':{}}
                record['books'].append(row)
                data=get('/api/v2/order_book/'+symbol+'/',row['receipt'])
                row.update(parse_book(data,market,row['receipt']['seen_ns']))
            record['status']='complete'
        except Exception as err:
            record['status']='stopped'
            record['error_type']=type(err).__name__
            if type(err) is ValueError and re.fullmatch('[a-z_]{1,36}',str(err)):
                record['issue']=str(err)
        finally:
            record['finished_ns']=time.time_ns()
            json.dump(record,out,indent=2,sort_keys=True,allow_nan=False)
            out.write('\n')
    return record


if __name__=='__main__':
    if sys.argv[1:] not in (['First'],['Second']):
        raise SystemExit('Specify one approved observation')
    data=collect(sys.argv[1])
    print(json.dumps({'visit':data['visit'],'status':data['status'],'books':len(data['books']),
                      'issue':data.get('issue'),'error':data.get('error_type')}))
