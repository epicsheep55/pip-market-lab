"""Synthetic coherent ±1 tick sensitivity examples, no market calls."""
from reachable_votes import HOME,HASHES,NOW,pure,prior,ref,spot,tally
from decimal import Decimal as D,localcontext,ROUND_HALF_EVEN,ROUND_HALF_UP,ROUND_DOWN
from fractions import Fraction as F
import json
parse=pure('director_public_parser','data/spot_public.py')
RULES=spot._RULES['majors']
def display(x):return format(x,'f')
def quant(x,n,mode):
    return x.quantize(D(1).scaleb(-n),rounding=mode)
def modes(x,y,n):
    return tuple(m for m in (ROUND_HALF_EVEN,ROUND_HALF_UP,ROUND_DOWN)if quant(x,n,m)==y)
def check(ok,reason):
    if not ok:raise ValueError(reason)
def compute(row,metadata,shift,daily_decimals,vwap_decimals):
    with localcontext()as context:
        context.prec=256
        return revised(row,metadata,shift,daily_decimals,vwap_decimals)
def revised(row,f,sign,dp,dw):
    check(sign in(-1,1),'requires one tick')
    check(f and f['symbol']==row['symbol'] and f['filterType']=='PRICE_FILTER','tick missing')
    tick,mn,mx=map(D,(f['tickSize'],f['minPrice'],f['maxPrice']))
    check(tick>0 and mn>=0 and mx>=0,'invalid tick')
    p,o,l,h,b,a,w,q,v,z,delta,reported=map(lambda k:D(row[k]),(
        'lastPrice','openPrice','lowPrice','highPrice','bidPrice','askPrice','weightedAvgPrice',
        'quoteVolume','volume','lastQty','priceChange','priceChangePercent'))
    new=p+sign*tick
    check(all(x>0 and x%tick==0 for x in (o,l,h,p,b,a,new)),'invalid price or off grid')
    check((not mn or new>=mn)and(not mx or new<=mx),'price filter')
    check(l<=o<=h and l<p<h and l<=new<=h,'ambiguous or changed extrema')
    check(b<a,'invalid book')
    check(row['count']>1 and 0<z<v and l*(v-z)<=q-z*p<=h*(v-z),'last trade or residual infeasible')
    check(delta==p-o,'daily change inconsistent')
    mr=modes(100*(p-o)/o,reported,dp)
    mw=modes(q/v,w,dw)
    check(mr and mw,'baseline rounding unresolved')
    check(float(new)!=float(p),'tick lost at float resolution')
    q1=q+(new-p)*z
    pct=100*(new-o)/o
    w1=q1/v
    values=[]
    for rp in mr:
        for rw in mw:
            alt=dict(row,lastPrice=display(new),priceChange=display(new-o),
                     quoteVolume=display(q1),priceChangePercent=display(quant(pct,dp,rp)),
                     weightedAvgPrice=display(quant(w1,dw,rw)))
            values.append((rp,rw,alt))
    return dict(last_in_book=b<=p<=a,revised_in_book=b<=new<=a,
                exact_daily=str(F(new-o)*100/F(o)),exact_vwap=str(F(q1)/F(v)),alternatives=values)
def evaluate(d,h):
    p=parse._spot(d,('ETH','USDT',5.0),NOW)
    result=tally(p,ref(RULES),h)
    assert not result['waiting']
    return dict(yes=result['yes'],passed=result['passed'],vetoes=result['vetoes'],
                no=[v['agent']for v in result['votes']if v['vote']=='NO'])
def check_all():
    f=dict(symbol='ETHUSDT',filterType='PRICE_FILTER',tickSize='.01',minPrice='.01',maxPrice='20000')
    row=dict(symbol='ETHUSDT',count=60000,lastPrice='100.01',openPrice='99.95',priceChange='0.06',
             priceChangePercent='0.060',highPrice='100.50',lowPrice='99.00',weightedAvgPrice='100',
             bidPrice='100',askPrice='100.02',bidQty='30',askQty='30',quoteVolume='50000000',
             volume='500000',lastQty='10')
    h=prior(99.90,99.90)
    observed=evaluate(row,h)
    fixed=evaluate(dict(row,lastPrice='100'),h)
    coupled=compute(row,f,-1,3,8)
    corrected=[evaluate(v,h) for _,_,v in coupled['alternatives']]
    assert observed['yes']==10 and fixed['yes']==9 and all(z['yes']==10 for z in corrected)
    small=dict(row,quoteVolume='25000000',volume='250000',bidQty='80',askQty='80',
               lowPrice='99.45',highPrice='100.46',openPrice='100',priceChange='0.01',priceChangePercent='0.010')
    t=prior(100,100)
    after=compute(small,f,-1,3,8)['alternatives'][0][-1]
    lagged=evaluate(small,t)
    coupled_cross=evaluate(after,t)
    assert (lagged['yes'],coupled_cross['yes'])==(12,7) and 'TURNOVER' in coupled_cross['no']
    # Exact daily change +0.0005% maps to either zero or positive after rounding.
    close=dict(row,openPrice='10000',lastPrice='10000.04',priceChange='0.04',
               priceChangePercent='0.000',highPrice='10100',lowPrice='9800',
               weightedAvgPrice='9999',quoteVolume='4999500000',bidPrice='10000.03',
               askPrice='10000.05',bidQty='0.30',askQty='0.30')
    alternatives=compute(close,f,1,3,8)
    scenarios={v['priceChangePercent']:evaluate(v,prior(9998,9998))for _,_,v in alternatives['alternatives']}
    assert {x['yes']for x in scenarios.values()}=={9,10}
    errors={}
    for key,d,m in [('missing_tick',row,None),('zero_tick',row,dict(f,tickSize='0')),
                    ('off_grid',row,dict(f,tickSize='.03')),('stale_metadata',row,dict(f,symbol='ETHUSDC')),
                    ('old_at_high',dict(row,highPrice='100.01'),f),
                    ('single_trade',dict(row,count=1),f),
                    ('impossible_residual',dict(row,lastQty='499999'),f),
                    ('daily_inconsistent',dict(row,priceChangePercent='0.301'),f),
                    ('vwap_inconsistent',dict(row,weightedAvgPrice='100.31'),f),
                    ('change_inconsistent',dict(row,priceChange='0.05'),f)]:
        try:compute(d,m,-1,3,8)
        except ValueError as ex:errors[key]=str(ex)
        else:raise AssertionError(key)
    b=compute(dict(row,bidPrice='100.01'),f,-1,3,8)
    assert b['last_in_book'] and not b['revised_in_book']
    results=dict(hashes=HASHES,fixed_vs_coupled=dict(input=row,before=observed,frozen=fixed,
                 revised=coupled['alternatives'][0][-1],coupled=corrected[0]),
                 cost_crossing=dict(before=lagged,after=coupled_cross,quote_volume=after['quoteVolume']),
                 rounding_ambiguity=scenarios,rejected=errors,one_sided_book_detection=True,
                 scope='Synthetic only. Exact source strings assumed. Rounding modes are sensitivities, not provider guarantees.')
    data=(json.dumps(results,indent=2)+'\n').encode()
    p=HOME/'coherent-tick.json'
    if p.exists():assert p.read_bytes()==data
    else:
        with p.open('xb')as dest:dest.write(data)
    print('before, frozen, revised',observed['yes'],fixed['yes'],corrected[0]['yes'])
    print('turnover crossing',coupled_cross,'rounded signs',scenarios,'rejections',len(errors))
if __name__=='__main__':check_all()
