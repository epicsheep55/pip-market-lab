"""Independent reader of a projected historic pair. No service, account or collector calls."""
from collections import Counter
from datetime import datetime,timezone
from decimal import Decimal,localcontext
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
import re

P=Path(__file__).resolve().parent
PAPER=P.parents[1]/'operator'/'paper'
SOURCES={
    'tape/Plan.md':'79ad3f2322dab8889eec53029d7422c3834d062f3bf37e407c58001f7fedde92',
    'tape/pair.py':'aafa447e981600f89223342c06ee49798ca92a4e39ebd256d400c92d32369219',
    'contrast/Plan.md':'fcaacf3e055751c2ca488679c81712ff2efd3b5f918fe8ef55683346ddc89ebc',
    'contrast/Observed.json':'4d72ccbb037f244e431b2eb25215912d02d0c325a2619b05e6c8e0024b87b865',
    'contrast/evaluate.py':'8330c1fd95b9e0bf696bd5b368362448872796757a156316590d6033d3cecea7',
    '../iex.py':'5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6'}
REGULAR=tuple('AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP'.split())
MOVERS=tuple('DFLI CYCU NWGL JLHL INTZ LXEH WXM LNKS JEM FFAI'.split())
NAMES=tuple(sorted(REGULAR+MOVERS))
FEEDS=('iex','sip')
SLOTS=tuple((n,f) for n in NAMES for f in FEEDS)
STATES=('unobserved','unattempted','interrupted','missing','unrecognized','invalid','wide','tight')
LOW='2026-12-30T17:40:03Z'
CUTOFF='2026-12-30T17:40:08Z'
MIN_READ='2026-12-30T17:56:00Z'
END_READ='2026-12-30T18:30:00Z'


def require(ok,code):
    if not ok:
        raise ValueError(code)


def unique(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,'duplicate_key')
        result[key]=value
    return result


def reject(_):
    raise ValueError('nonfinite')


def decode(raw):
    require(type(raw) is bytes and 2<=len(raw)<=2_000_000,'packet_size')
    return json.loads(raw.decode('utf8'),parse_constant=reject,parse_float=Decimal,object_pairs_hook=unique)


def pin_sources():
    # Source files are hashed only, never loaded as Python modules.
    for name,digest in SOURCES.items():
        require(sha256((PAPER/name).read_bytes()).hexdigest()==digest,'source_pin')
    old=decode((PAPER/'contrast/Observed.json').read_bytes())
    expected=sorted(NAMES+('SPY','TEVA','VNQ'))
    require(len(NAMES)==len(set(NAMES))==28 and old['symbols']==expected,'roster')
    target=[item['symbol'] for group in ('gainers','losers') for item in old['movers'][group]]
    require(tuple(target)==MOVERS,'mover_list')


def ns(t):
    require(type(t) is str,'time')
    m=re.fullmatch(r'(2026-12-30T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)',t)
    require(m,'time')
    x=datetime.fromisoformat(m[1]).replace(tzinfo=timezone.utc)
    return int(x.timestamp())*10**9+int((m[2] or '').ljust(9,'0'))


def mark(v):
    return dict(state=v,why=v,spread=None,age_ns=None)


def numeric(v):
    require(type(v) in (int,Decimal,float),'price')
    x=Decimal(str(v))
    require(x.is_finite() and Decimal('0.000001')<=x<=10_000_000 and x.as_tuple().exponent>=-10,'price')
    return F(x)


def quote(sym,feed,rows):
    """An earlier row can disqualify timing but can never supply a price."""
    result=mark('invalid')
    if not rows or len(rows)>2 or any(type(x) is not dict for x in rows):
        return dict(result,why='row_shape')
    try:
        t=[ns(x.get('t')) for x in rows]
    except (ValueError,OverflowError):
        return dict(result,why='time')
    if any(not ns(LOW)<=v<=ns(CUTOFF) for v in t):
        return dict(result,why='outside')
    if len(t)==2 and t[1]>=t[0]:
        return dict(result,why='tie' if t[0]==t[1] else 'reversal')
    row=rows[0]
    result['age_ns']=ns(CUTOFF)-t[0]
    expected=dict(country='US',primary='XNAS',currency='USD',symbol=sym,S=sym,feed=feed)
    if feed=='iex':
        expected['venue']='IEX'
    if any(row.get(k,v)!=v for k,v in expected.items()) or {'error','errors','message','code'}&row.keys():
        return dict(result,why='identity')
    if row.get('z')!='C':
        return dict(result,why='tape')
    if row.get('c')!=['R']:
        return dict(result,why='condition')
    for k in ('bx','ax'):
        venue=row.get(k)
        if type(venue) is not str or not re.fullmatch('[A-Z]',venue):
            return dict(result,why='venue')
        if (feed=='iex' or row.get('venue')=='IEX') and venue!='V':
            return dict(result,why='venue')
    if any(type(row.get(k)) is not int or not 1<=row[k]<=10**9 for k in ('bs','as')):
        return dict(result,why='size')
    try:
        bid,ask=(numeric(row.get(k)) for k in ('bp','ap'))
    except (ValueError,ArithmeticError):
        return dict(result,why='price')
    if bid>=ask:
        return dict(result,why='locked_or_crossed')
    gap=20000*(ask-bid)/(ask+bid)
    state='tight' if gap<=25 else 'wide'
    return dict(result,state=state,why=state,spread=gap)


def cells(packet):
    if packet is None:
        return {slot:mark('unobserved') for slot in SLOTS}
    mandatory={'research_only','orders','symbols','queries','endpoint','source_sha256','plan_sha256',
               'rows','started','ended','start','end','coverage'}
    require(type(packet) is dict and mandatory<=packet.keys()<=mandatory|{'error'},'schema')
    require(packet['research_only'] is True and type(packet['orders']) is int and packet['orders']==0,'authority')
    require(packet['symbols']==list(NAMES),'wrong_or_duplicate_roster')
    require(packet['endpoint']=='Alpaca Trading Paper' and packet['start']==LOW and packet['end']==CUTOFF,
            'wrong_reference')
    require(packet['source_sha256']==SOURCES['tape/pair.py'] and packet['plan_sha256']==SOURCES['tape/Plan.md'],'provenance')
    rows=packet['rows']
    n=packet['queries']
    require(type(rows) is list and type(n) is int and len(rows)<=n<=56 and n-len(rows)<=1,'query_count')
    done=packet['coverage']=='requested'
    if done:
        require(n==len(rows)==56 and 'error' not in packet,'incomplete_request')
    else:
        require(packet['coverage']=='partial' and type(packet.get('error')) is str and packet['error'],'missing_failure')
    before,end=ns(packet['started']),ns(packet['ended'])
    require(ns(MIN_READ)<=before<ns(END_READ) and before<=end,'read_window')
    out={key:mark('unattempted') for key in SLOTS}
    for i,row in enumerate(rows):
        require(type(row) is dict and set(row)=={'feed','symbol','data','status','seen'},'response_shape')
        slot=SLOTS[i]
        require((row['symbol'],row['feed'])==slot,'out_of_sequence_or_duplicate')
        receipt=ns(row['seen'])
        require(before<=receipt<=end and receipt>ns(MIN_READ),'receipt_clock')
        before=receipt
        data,status=row['data'],row['status']
        require(type(data) is list and len(data)<=2,'row_count')
        if status=='present':
            require(1<=len(data)<=2,'empty_present')
            out[slot]=quote(*slot,data)
        else:
            require(status in ('missing','unrecognized') and not data,'wrong_status')
            if status=='unrecognized':
                require(not done and i+1==n==len(rows),'nonterminal_unknown')
            out[slot]=mark(status)
    if n>len(rows):
        out[SLOTS[len(rows)]]=mark('interrupted')
    # The request context can also fail as it closes after the last row.
    # Retain the prefix and the explicit failure, even at 56 responses.
    return out


def text(value):
    if value is None:
        return None
    with localcontext() as context:
        context.prec=80
        return format(Decimal(value.numerator)/Decimal(value.denominator),'.8f')


def summarize(c,syms):
    names=sorted(syms)
    breakdown={}
    for f in FEEDS:
        samples=[c[n,f] for n in names]
        counts=Counter(x['state'] for x in samples)
        valid=counts['tight']+counts['wide']
        details={state:counts[state] for state in STATES}
        assert sum(details.values())==len(names)
        breakdown[f]=dict(denominator=len(names),states=details,
                          attempted=len(names)-counts['unobserved']-counts['unattempted'],
                          returned=sum(counts[s] for s in ('missing','unrecognized','invalid','tight','wide')),
                          present=valid+counts['invalid'],price_valid=valid,
                          eligible_symbols=[n for n in names if c[n,f]['state']=='tight'],
                          invalid_reasons=dict(Counter(s['why'] for s in samples if s['state']=='invalid')))
    quadrants={k:[] for k in ('both','iex_only','sip_only','neither')}
    pairs=[]
    deltas=[]
    raw_pairs=0
    for name in names:
        i,j=(c[name,f] for f in FEEDS)
        x,y=i['state']=='tight',j['state']=='tight'
        quadrants['both' if x and y else 'iex_only' if x else 'sip_only' if y else 'neither'].append(name)
        if all(v['state'] in ('tight','wide','invalid') for v in (i,j)):
            raw_pairs+=1
        if i['spread'] is None or j['spread'] is None:
            continue
        difference=j['spread']-i['spread']
        deltas.append(difference)
        pairs.append(dict(symbol=name,iex_bps=text(i['spread']),sip_bps=text(j['spread']),
                          sip_minus_iex_bps=text(difference),iex_age_ns=i['age_ns'],sip_age_ns=j['age_ns'],
                          tighter='sip' if difference<0 else 'iex' if difference>0 else 'equal'))
    assert len(quadrants['both'])<=len(pairs)<=raw_pairs<=len(names)
    assert sum(map(len,quadrants.values()))==len(names)
    return dict(symbols=len(names),expected_slots=2*len(names),by_feed=breakdown,
                paired_present=raw_pairs,paired_valid=len(pairs),paired_eligible=len(quadrants['both']),
                overlap=quadrants,eligible_difference_sip_minus_iex=len(quadrants['sip_only'])-len(quadrants['iex_only']),
                mean_sip_minus_iex_bps=text(sum(deltas,F())/len(deltas)) if deltas else None,
                sip_tighter=sum(d<0 for d in deltas),iex_tighter=sum(d>0 for d in deltas),
                equal_spread=sum(d==0 for d in deltas),
                equal_source_time=sum(a['iex_age_ns']==a['sip_age_ns'] for a in pairs),pairs=pairs)


def evaluate(packet):
    c=cells(packet)
    groups={k:summarize(c,names) for k,names in (('all',NAMES),('regular',REGULAR),('movers',MOVERS))}
    return dict(research_only=True,orders=0,live_authority=False,cutoff=CUTOFF,
                comparison='Quote availability and spread at a fixed historical cutoff only.',
                request_state=packet['coverage'] if packet else 'unobserved',
                queries=packet['queries'] if packet else None,
                returned=len(packet['rows']) if packet else None,
                failure=packet.get('error') if packet else None,groups=groups,
                outcomes=[dict(symbol=n,**{f:c[n,f]['why'] for f in FEEDS}) for n in NAMES])


def evaluate_bytes(raw):
    pin_sources()
    p=decode(raw)
    require(type(p) is dict,'no_packet')
    return dict(evaluate(p),receipt_sha256=sha256(raw).hexdigest())
