"""Pure validation of the anonymous, timestamped Bitstamp projections."""
from decimal import Decimal
from email.utils import parsedate_to_datetime
from fractions import Fraction
from datetime import timedelta
from pathlib import Path
from hashlib import sha256
import json
import re

HERE=Path(__file__).resolve().parent
MARKETS=('BTC-USD','ETH-USD','SOL-USD')
MODEL_STEP={'BTC-USD':8,'ETH-USD':8,'SOL-USD':3}
N=10**9
DEADLINE_NS=1798650540*N
FIRST='bd6ac051626b9c621053cbe5e9c9911e5a82808c3400d9fa27f8ee9678dcb4bb'
DETAIL_FIELDS=('market','point','receipt','source_us','source_seconds','age_ns')


def must(condition,reason):
    if not condition:
        raise ValueError(reason)


def no_duplicates(pairs):
    x={}
    for k,v in pairs:
        must(k not in x,'duplicate')
        x[k]=v
    return x


def no_float(s):
    raise ValueError('unexpected_float')


def decode(raw):
    return json.loads(raw.decode('utf8'),object_pairs_hook=no_duplicates,
                      parse_constant=no_float,parse_float=no_float)


def read(name,expected):
    raw=(HERE/name).read_bytes()
    must(sha256(raw).hexdigest()==expected,'changed_source')
    return decode(raw)


def positive(value):
    must(type(value) is str and re.fullmatch('[0-9]{1,15}(?:[.][0-9]{1,18})?',value)
         and Decimal(value)>0,'price_or_size')
    return Fraction(value)


def int64(value):
    return type(value) is int and 0<value<2**63


def receipt(item,path,start,finish):
    must(type(item) is dict and item['path']==path and type(item['status']) is int
         and item['status']==200,'request')
    begin,seen=item['start_ns'],item['seen_ns']
    must(all(int64(v) for v in (begin,seen,item['elapsed_ns'],item['bytes']))
         and start<=begin<=seen<=finish and item['bytes']<=4*1024*1024,'incomplete_receipt')
    must(type(item['sha256']) is str and re.fullmatch('[0-9a-f]{64}',item['sha256']),'body_digest')
    dt=parsedate_to_datetime(item['date'])
    must(dt.utcoffset()==timedelta(0),'http_date')
    cache=item['age']
    must(cache is None or (type(cache) is str and re.fullmatch('[0-9]{1,8}',cache)),'cache')
    # A date is only an HTTP check. The exchange book supplies its own time.
    must(0<=seen-int(dt.timestamp())*N<=15*N and int(cache or 0)<=15,'http_age')
    return seen


def market_rule(r,market):
    must(type(r) is dict and r['name']==market.replace('-','/') and
         r['market_symbol']==market.replace('-','').lower() and r['market_type']=='SPOT'
         and r['base_currency']==market[:3] and r['counter_currency']=='USD','identity')
    must(all(r[k]=='Enabled' for k in ('matching','trading','instant_and_market_orders')),'status')
    # This trial only implements the disclosed quote minimum and precisions.
    # New bounds require an updated model, not a silent assumption.
    must(all(r[k] is None for k in ('minimum_order_amount','maximum_order_amount',
                                    'maximum_order_value','tick_size')),'unmodeled_rule')
    must(all(type(r[k]) is int and 0<=r[k]<=12 for k in ('base_decimals','counter_decimals')),
         'precision')
    minimum=positive(r['minimum_order_value'])
    step=min(r['base_decimals'],MODEL_STEP[market])
    return {'min_notional':r['minimum_order_value'] if minimum>=1 else '1',
            'base_step':format(Decimal(1).scaleb(-step),'f')}


def assess(packet,visit):
    """Use one complete receipt, closed on incomplete or contradictory inputs."""
    must(visit in ('First','Second') and type(packet) is dict and packet['visit']==visit
         and packet['venue']=='Bitstamp' and packet['status']=='complete'
         and packet['research_only'] is True and type(packet['orders']) is int and packet['orders']==0,
         'incomplete_visit')
    start,finish=packet['started_ns'],packet['finished_ns']
    must(int64(start) and int64(finish) and start<=finish<=DEADLINE_NS,'deadline')
    must(type(packet['rules']) is dict and set(packet['rules'])==set(MARKETS),'rule_scope')
    books=packet['books']
    must(type(books) is list and len(books)==3 and [b['market'] for b in books]==list(MARKETS),'book_scope')
    previous=receipt(packet['rules_receipt'],'/api/v2/markets/',start,finish)
    out={}
    for market,b in zip(MARKETS,books):
        rule=packet['rules'][market]
        must(type(b) is dict and set(b)==set(DETAIL_FIELDS),'book_shape')
        path='/api/v2/order_book/'+market.replace('-','').lower()+'/'
        seen=receipt(b['receipt'],path,previous,finish)
        previous=seen
        try:
            terms=market_rule(rule,market)
            source_us=b['source_us']
            must(int64(source_us) and int64(b['source_seconds'])
                 and source_us//10**6==b['source_seconds'],'source_time')
            age=seen-source_us*1000
            must(type(b['age_ns']) is int and b['age_ns']==age and 0<=age<=15*N,'source_age')
            p=b['point']
            must(type(p) is dict and set(p)=={'market','seen_ms','source_ms','ask','bid',
                                              'ask_size','bid_size'} and p['market']==market,'asset')
            must(int64(p['seen_ms']) and int64(p['source_ms']) and p['seen_ms']==seen//10**6
                 and p['source_ms']==source_us//1000,'projection_time')
            must(positive(p['ask'])>positive(p['bid']),'crossed')
            for key in ('ask','bid','ask_size','bid_size'):
                places=rule['base_decimals' if key.endswith('size') else 'counter_decimals']
                must((positive(p[key])*10**places).denominator==1,'display_precision')
            out[market]={'p':p,'rule':rule,'terms':terms,'source_ns':source_us*1000,
                         'seen_ns':seen,'age_ns':age,'issue':None}
        except (KeyError,TypeError,ValueError,ArithmeticError) as exc:
            out[market]={'issue':str(exc) if type(exc) is ValueError else 'invalid_book'}
    return out


def checked(packet,visit):
    if packet is None:
        return {m:{'issue':'missing_visit'} for m in MARKETS}
    try:
        return assess(packet,visit)
    except (ValueError,TypeError,KeyError,IndexError,ArithmeticError,AttributeError) as exc:
        why=str(exc) if type(exc) is ValueError else 'invalid_receipt'
        return {m:{'issue':why} for m in MARKETS}


def compare(first,second):
    if first['issue'] or second['issue']:
        return first['issue'] or second['issue']
    if first['rule']!=second['rule']:
        return 'changed_rules'
    for key in ('seen_ns','source_ns'):
        if not 30*N<=second[key]-first[key]<=3600*N:
            return key+'_gap'
    return None
