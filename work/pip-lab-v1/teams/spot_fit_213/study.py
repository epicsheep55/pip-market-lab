"""PIP-213. Read saved public references offline. Decimal for lots, binary only to match the archived 248-sale calculation."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, UTC
from decimal import Decimal as D, getcontext, ROUND_FLOOR
from email.utils import parsedate_to_datetime
import csv, json, io, math, sys, hashlib
getcontext().prec=50
assert sys.version_info[:2]==(3,12) and __debug__
HERE=Path(__file__).resolve().parent
BASES='BNB BTC ETH SOL TAO XRP ZEC'.split()
SHOTS='kucoin_rules kucoin_quotes kucoin_usdt kraken_rules kraken_quotes'.split()
INPUT=['Freeze.json','Clarification.md','study.py']+[p+'.json' for p in SHOTS]
KRAKEN_FEE=D('0.008')
def sha(data):
    return hashlib.sha256(data).hexdigest()
def hashes(files):
    return {name:sha((HERE/name).read_bytes()) for name in files}
def read(name):
    return json.loads((HERE/name).read_bytes())
def disp(x):
    if isinstance(x,D):
        return format(x,'f')
    raise TypeError()
def write_json(x):
    return (json.dumps(x,ensure_ascii=False,default=disp,sort_keys=True,indent=2)+'\n').encode()
def write_csv(rows):
    out=io.StringIO()
    keys=list(rows[0])
    w=csv.DictWriter(out,fieldnames=keys,lineterminator='\n')
    w.writeheader()
    for row in rows:
        assert set(row)==set(keys)
        w.writerow({k:disp(v) if isinstance(v,D) else v for k,v in row.items()})
    return out.getvalue().encode()
def save(name,body):
    with (HERE/name).open('xb') as f:
        f.write(body)
def floor_step(x,step):
    assert x>=0 and step>0
    return (x/step).to_integral_value(rounding=ROUND_FLOOR)*step
def reserve(budget):
    return budget*(1-D('.999')**2)+D('.000620')
def validate():
    freeze=read('Freeze.json')
    assert freeze['inputs']==hashes(freeze['inputs'])
    t=datetime.fromisoformat(freeze['at'])
    times={}
    for key in SHOTS:
        r=read(key+'.json')
        assert r['method']=='GET' and r['status']==200 and 'failure' not in r and len(r['sha256'])==64
        first=datetime.fromisoformat(r['start'])
        last=datetime.fromisoformat(r['end'])
        date=parsedate_to_datetime(r['date'])
        assert t<=first<=last and abs((last-date).total_seconds())<=300
        times[key]=[first.isoformat(),last.isoformat(),date.isoformat()]
        t=last
    source_time=datetime.fromtimestamp(read('kucoin_quotes.json')['time']/1000,UTC)
    assert abs((t-source_time).total_seconds())<=300 and (t-datetime.fromisoformat(freeze['at'])).total_seconds()<=300
    return {'capture':times,'ticker_time_kucoin':source_time.isoformat(),'ticker_time_kraken':None}
def instruments():
    found={}
    for venue in ['kucoin','kraken']:
        src=read(venue+'_rules.json')['items']
        marks=read(venue+'_quotes.json')['items']
        if venue=='kucoin':
            for s in src:
                symbol=s['symbol']
                b=s['baseCurrency']
                assert symbol==b+'-USDT' and s['quoteCurrency']==s['feeCurrency']=='USDT'
                a,=[m for m in marks if m['symbol']==symbol]
                assert D(a['takerCoefficient'])==D(s['takerFeeCoefficient'])==1 and s['feeCategory']==1 and not s['callauctionIsEnabled']
                d=dict(venue=venue,base=b,active=s['enableTrading'],ask=D(a['sell']),bid=D(a['buy']),last=D(a['last']),
                       step=D(s['baseIncrement']),tick=D(s['priceIncrement']),min_base=D(s['baseMinSize']),max_base=D(s['baseMaxSize']),
                       min_cost=D(s['minFunds']),min_quote=D(s['quoteMinSize']),max_quote=D(s['quoteMaxSize']),quote_step=D(s['quoteIncrement']),
                       taker=D(a['takerFeeRate']),ask_depth=D(a['bestAskSize']),bid_depth=D(a['bestBidSize']))
                found[venue,b]=d
        else:
            for k,s in src.items():
                b=s['altname'].removesuffix('USDT').replace('XBT','BTC')
                assert b in BASES and s['quote']=='USDT' and not s['fees']
                a=marks[k]
                d=dict(venue=venue,base=b,active=s['status']=='online',ask=D(a['a'][0]),bid=D(a['b'][0]),last=D(a['c'][0]),
                       step=D(s['lot_multiplier'])*D(10)**-s['lot_decimals'],tick=D(s['tick_size']),min_base=D(s['ordermin']),max_base=None,
                       min_cost=D(s['costmin']),min_quote=None,max_quote=None,quote_step=None,
                       taker=KRAKEN_FEE,ask_depth=None,bid_depth=None)
                found[venue,b]=d
        assert len(src)==len(marks)==sum(key[0]==venue for key in found)
    for v in found.values():
        assert v['ask']>=v['bid']>0 and v['last']>0 and v['tick']>0 and v['step']>0 and 0<v['taker']<1
        assert v['min_base']%v['step']==0
    return found
def size_check(d,cents):
    total=D(cents)/100
    ask,bid,last=d['ask'],d['bid'],d['last']
    fee=d['taker']
    kucoin=d['venue']=='kucoin'
    unit_cost=ask*(1+fee)
    qty=floor_step(total/unit_cost,d['step'])
    zero_qty=floor_step(total/ask,d['step'])
    base_ok=qty>=d['min_base'] and (d['max_base'] is None or qty<=d['max_base'])
    ask_gross=qty*ask
    cost=qty*unit_cost
    assert cost<=total<(qty+d['step'])*unit_cost and qty<=zero_qty and qty%d['step']==0
    target=qty*last if kucoin else ask_gross
    funds=floor_step(total/(1+fee),d['quote_step']) if kucoin else None
    funds_test=d['min_quote']<=funds<=d['max_quote'] and funds>=d['min_cost'] if kucoin else None
    bid15=floor_step(bid*D('.85'),d['tick'])
    last15=floor_step(last*D('.85'),d['tick'])
    sell_target=qty*(last if kucoin else bid)
    stress_target=qty*(last15 if kucoin else bid15)
    net=qty*bid*(1-fee)
    net_stress=qty*bid15*(1-fee)
    loss=cost-net
    assert loss==qty*(ask-bid)+qty*(ask+bid)*fee and loss>=0
    fail=[]
    if not d['active']: fail.append('inactive')
    if not base_ok: fail.append('base')
    if target<d['min_cost']: fail.append('buy-value')
    if ask_gross<d['min_cost']: fail.append('ask-value')
    if sell_target<d['min_cost']: fail.append('sale-value')
    if stress_target<d['min_cost']: fail.append('stress-value')
    return dict(venue=d['venue'],base=d['base'],cents=cents,qty=qty,base_ok=base_ok,zero_fee_qty=zero_qty,
                zero_fee_base_ok=zero_qty>=d['min_base'],funds=funds,funds_ok=funds_test,
                entry_gross=ask_gross,entry_test_value=target,entry_value_ok=target>=d['min_cost'],
                entry_fee=qty*ask*fee,entry_cost=cost,cash_left=total-cost,cash_left_pct=100*(total-cost)/total,
                bid_gross=qty*bid,sale_test_value=sell_target,sale_value_ok=sell_target>=d['min_cost'],
                sale_fee=qty*bid*fee,sale_net=net,sale_recovered=total-cost+net,
                bid_15=bid15,last_15=last15,stress_gross=qty*bid15,stress_test_value=stress_target,stress_value_ok=stress_target>=d['min_cost'],
                stress_fee=qty*bid15*fee,stress_net=net_stress,stress_recovered=total-cost+net_stress,
                roundtrip_loss=loss,ticket_allowance=reserve(total),size_allowance=reserve(cost),under_allowance=loss<=reserve(total),
                under_size_allowance=loss<=reserve(cost),quantity_both_sides_and_stress=not fail,failures='|'.join(fail),
                ask_size_ok=qty<=d['ask_depth'] if d['ask_depth'] is not None else None,bid_size_ok=qty<=d['bid_depth'] if d['bid_depth'] is not None else None)
def boundary():
    assert floor_step(D('.00999'),D('.001'))==D('.009') and floor_step(D('.01'),D('.001'))==D('.01')
    v=dict(venue='kucoin',base='test',active=True,ask=D('1'),bid=D('1'),last=D('1'),taker=D('0'),min_base=D('.5'),
           max_base=D(1000),min_cost=D('.425'),min_quote=D('.1'),max_quote=D(50),step=D('.1'),tick=D('.01'),
           quote_step=D('.01'),ask_depth=D('.5'),bid_depth=D('.49'))
    a=size_check(v,50)
    assert a['quantity_both_sides_and_stress'] and a['stress_test_value']==D('.425') and a['ask_size_ok'] and not a['bid_size_ok']
    assert not size_check(v,49)['base_ok'] and size_check(v,49)['funds_ok']
    assert size_check({**v,'last':D('.99')},50)['failures']=='stress-value'
    assert size_check({**v,'taker':D('.001')},50)['qty']==D('.4')
    try: floor_step(D(1),D(0))
    except AssertionError: pass
    else: raise AssertionError
def schedule(instr):
    with (HERE/'../price_room/Sales.csv').open(encoding='utf-8-sig') as f:
        tape=list(csv.DictReader(f))
    fees={b:float(d['taker']) for (venue,b),d in instr.items() if venue=='kucoin'}
    assert set(fees)==set(BASES)
    out={}
    for period in ['validation','later']:
        tape1=sorted([r for r in tape if r['key']=='majors|11|'+period],key=lambda x:int(x['decision']))
        assert len(tape1)==124
        cash=8_000_000
        end=0
        changes=[]
        fixed=[]
        standard=[]
        raw=[]
        for s in tape1:
            p=int(s['principal'])
            assert p==620000 and end<=int(s['entry'])<int(s['sale']) and int(s['entry'])-int(s['decision'])==3600
            assert p*10<=cash
            end=int(s['sale'])
            rate=fees[s['symbol'].removesuffix('USDT')]
            ratio=float.fromhex(s['ratio_hex'])
            assert math.isfinite(ratio) and ratio>0
            net=math.floor(p*(1-rate)**2*ratio)-p
            assert net==int(s['base_10'])
            cash+=net
            changes.append(net)
            fixed.append(net-620)
            standard.append(int(s['base_20'])-6200)
            raw.append(int(s['base_0']))
        out[period]={'n':len(changes),'nominal_cash_change_micros':sum(changes),'ending_cash_micros':cash,
            'without_largest_micros':sum(changes)-max(changes),'best_micros':max(changes),
            'original_low_micros':sum(fixed),'original_standard_micros':sum(standard),'before_cost_micros':sum(raw)}
    return out
def funding():
    x=read('kucoin_usdt.json')
    assert x['currency']=='USDT'
    data=x['items']
    assert len(data)==len({r['chainId'] for r in data})
    enabled=[r for r in data if r['isWithdrawEnabled']]
    cost=min(D(r['withdrawalMinFee']) for r in enabled)
    assert all(r['withdrawalMinFee']==r['withdrawMinFee'] and r['withdrawalMinSize']==r['withdrawMinSize'] for r in data)
    return {'records':len(data),'deposit_enabled':sum(r['isDepositEnabled'] for r in data),'deposit_min_unknown':sum(r['depositMinSize'] is None for r in data),
          'withdraw_enabled':len(enabled),'disabled':[r['chainId'] for r in data if not r['isWithdrawEnabled']],
          'min_withdraw_fee':cost,'min_fee_share_of_8_pct':cost*100/8,
          'lowest_enabled':[r['chainId'] for r in enabled if D(r['withdrawalMinFee'])==cost],
          'nonzero_rate':[r['chainId'] for r in data if D(r['withdrawFeeRate'])>0],
          'min_over_8':[r['chainId'] for r in enabled if D(r['withdrawalMinSize'])>8]}
def compute():
    boundary()
    timing=validate()
    instr=instruments()
    rows=[]
    overview={}
    for venue in ['kucoin','kraken']:
        info=overview[venue]={}
        for b in BASES:
            if (venue,b) not in instr:
                info[b]={'status':'no-pair-in-response','budgets_missing':21}
                continue
            d=instr[venue,b]
            local=[size_check(d,c) for c in range(42,63)]
            rows.extend(local)
            works=[r['cents'] for r in local if r['quantity_both_sides_and_stress']]
            info[b]={'status':'priced','passing_budgets':len(works),'first_working_cent':min(works,default=None),
                     'min_base_value':d['min_base']*d['ask'],'min_base_cost':d['min_base']*d['ask']*(1+d['taker']),
                     'max_ask_for_base_at_62c':D('.62')/((1+d['taker'])*d['min_base']),
                     'instrument':d,'at_62':local[-1]}
    for i in range(2):
        data=read('../../field/'+str(i)+'.json')
        assert not data['halt'] and data['attempts'][0]['method']=='exchangeInfo' and data['attempts'][0]['status']==200
        mins={b:D(data['min'][b+'USDT']) for b in BASES}
        assert set(mins.values())=={D(5)}
        overview['binance_'+str(i)]={'minimums':mins,'utc':datetime.fromtimestamp(data['attempts'][0]['end'],UTC).isoformat()}
    return {'Summary.json':write_json({'timing':timing,'markets':overview,'funding':funding(),'prior_fee_only':schedule(instr),
            'target_rows':len(BASES)*21*2,'calculated':len(rows),'absent':len(BASES)*21*2-len(rows)}),'Sizing.csv':write_csv(rows)}
if __name__=='__main__':
    assert sys.argv[1:] in [['seal'],['calculate'],['check']]
    if sys.argv[1]=='seal':
        save('AnalysisSeal.json',write_json({'at':datetime.now(UTC).isoformat(),'inputs':hashes(INPUT)}))
    else:
        assert read('AnalysisSeal.json')['inputs']==hashes(INPUT)
        result=compute()
        if sys.argv[1]=='calculate':
            for name,data in result.items():
                save(name,data)
        else:
            for name,data in result.items():
                assert (HERE/name).read_bytes()==data
        print('Verified',[(k,sha(v)) for k,v in result.items()])
