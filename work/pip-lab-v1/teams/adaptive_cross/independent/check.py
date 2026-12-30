"""Post-seal reconciliation and adverse mechanics tests. Reject changed inputs."""
from collections import Counter,defaultdict
import csv
from datetime import date
from decimal import Decimal as D
import json
from history import HOME, SYMBOLS, COINS, DAY, digest, load, require
from ledger import Cashbook, INITIAL, ZERO
from engine import obj, expected_hashes, ADVISERS, top_two

LEAD=HOME.parent
KEY=['span','policy','cost','mode']
unusual=[]
checked=Counter()
max_diff=defaultdict(lambda:ZERO)


def fail_if_bad(name,expr):
    checked[name]+=1
    if not expr:
        if len(unusual)<20:
            unusual.append(str(name))
        checked['differences']+=1


def compare(name,a,b,tol='1E-9'):
    error=abs(D(a)-D(b))
    max_diff[name]=max(max_diff[name],error)
    fail_if_bad(name,error<=D(tol))


def rows(base,name):
    with (base/(name+'.csv')).open(newline='') as f:
        yield from csv.DictReader(f)


def unique(base,name,fields):
    lookup={}
    for row in rows(base,name):
        key=tuple(row[k] for k in fields)
        require(key not in lookup, 'Repeated key '+name)
        lookup[key]=row
    return lookup


def joined(name,fields):
    lookup=unique(HOME,name,fields)
    for row in rows(LEAD,name):
        key=tuple(row[k] for k in fields)
        ours=lookup.pop(key)
        yield key,row,ours
    require(not lookup, 'Missing rows '+name)


def verify_replay():
    for _,p,q in joined('Targets',['cost','month','policy']):
        for k in SYMBOLS:
            compare('weights',p[k],q[k],'1E-17')
    choices=unique(HOME,'Scores',['cost','month'])
    for row in rows(LEAD,'Picks'):
        key=row['cost'],row['month']
        if key[1]<'2020-07':
            fail_if_bad('initial_equal',row['first']==row['second']=='Equal' and not any(row[k] for k in ADVISERS))
        else:
            own=choices.pop(key)
            w=own['choices'].split()+['Cash']*(2-int(own['funded']))
            fail_if_bad('funded_slots',w==[row['first'],row['second']])
            for k in ADVISERS:
                compare('scores',row[k],own[k],'1E-9')
    require(not choices,'Missing choices')
    extrema=defaultdict(list)
    position_counts={}
    for key,p,q in joined('Months',KEY+['month']):
        for k in ['buys','sales','closures','refused']:
            compare('monthly_counts',p[k],q[k],'0')
        for k in ['cash','economic','liquid','realized','basis','change','paid','due','fees']:
            compare('monthly_money',p[k],q[k])
        compare('unrealized',p['open_pnl'],D(q['economic'])-INITIAL-D(q['realized']))
        extrema[key[:4]].append(D(q['change']))
        if key[0]=='Long':
            position_counts[key]=(int(p['buys']),int(p['sales']),int(p['closures']))
    for key,p,q in joined('Accounts',KEY):
        for k in ['economic','cash','paid','fees']:
            compare('economic',p[k],q[k])
        for k in ['buys','sales','closures','refused','full_payments','gain_months','loss_months']:
            compare('account_counts',p[k],q[k],'0')
        for k in SYMBOLS:
            compare('contributions',p[k+'_pnl'],q[k],'1E-16')
        compare('daily_count',p['days'],q['daily_marks'],'0')
        compare('largest_dollar_loss',p['dd_dollars'],q['max_loss'])
        compare('daily_fraction',p['max_drawdown'],q['max_drawdown'],'1E-17')
        for day,field in [('dd_peak','peak'),('dd_trough','trough')]:
            if q[field]!='initial':
                fail_if_bad('dated_extremes',p[day]==q[field])
            else:
                first_month=key[0] if len(key[0])==7 else ('2024-01' if key[0]=='Late' else '2020-01')
                initial_day=date.fromisoformat(first_month+'-01')-DAY
                fail_if_bad('dated_initial',p[day]==str(initial_day))
        compare('monthly_extremes',p['best'],max(extrema[key]))
        compare('monthly_extremes',p['worst'],min(extrema[key]))
    return position_counts


def long_orders(counts):
    market,_=load()
    history=defaultdict(list)
    events=defaultdict(Counter)
    for row in rows(LEAD,'Trades'):
        key=tuple(row[k] for k in KEY)
        history[key].append(row)
        events[key+(row['day'][:7],)][row['leg']=='Buy']+=1
        events[key+(row['day'][:7],)]['closed']+=int(row['closed'])
    for key,counts_month in counts.items():
        event=events[key]
        fail_if_bad('monthly_tape_count',counts_month==(event[True],event[False],event['closed']))
    require(len(history)==100 and not any(k[1]=='Cash' for k in history),'Noncash long policy coverage')
    for key,orders in history.items():
        cash=Cashbook(key[2]=='Stress')
        previous=date(2019,12,31)
        for order in orders:
            d=date.fromisoformat(order['day'])
            i=(d.year-2020)*12+d.month-1
            side=order['leg']
            k=order['name']
            coin=k in COINS
            expected=market.sessions[i][0 if side=='Sell' or i==0 else 4]+DAY*int(coin)
            if side=='End':
                expected=market.ends[i] if coin else market.sessions[i][-1]
            fail_if_bad('clocks',d==expected and d>=previous and (coin or d in market.stocks))
            previous=d
            price=market.open[d][k] if coin and side!='End' else market.close[d][k]
            volume=market.volume[d-DAY*(2 if side!='End' else 1)][k] if coin else None
            amount=D(order['gross'])/price
            fail_if_bad('units',amount>0 and amount*10**8==int(amount*10**8))
            if coin:
                fail_if_bad('coin_size',D(order['gross'])>=5 and amount*100<=volume)
            charge=amount*price*cash.rates[k]+cash.flat[k]
            compare('order_charge',charge,order['charge'],'1E-30')
            require(D(order['settled_cash'])>=0 and D(order['pending'])>=0,'Negative cash')
            if side=='Buy':
                fail_if_bad('settlement',not D(order['pending']))
                cash.units[k]+=amount
                cash.cost[k]+=amount*price+charge
                profit=ZERO
            else:
                require(0<amount<=cash.units[k],'Sale of unheld position')
                basis=cash.cost[k]*(amount/cash.units[k])
                profit=amount*price-charge-basis
                cash.cost[k]-=basis
                cash.units[k]-=amount
            compare('realized_event',profit,order['realized'],'1E-29')
            fail_if_bad('closes',int(order['closed'])==int(not cash.units[k]))
        require(not any(cash.units.values()),'Open position after final sale')


def adverse():
    rejected=[]
    def blocked(name,reason,operation):
        try:
            operation()
        except ValueError as exc:
            require(reason in str(exc),'Unexpected rejection')
            rejected.append(name)
            return
        raise ValueError('False approval '+name)
    b=Cashbook(False)
    b.order('BTC',D(100),D('0.01'),purchase=D(1000))
    require(b.rejected==1 and b.funds==INITIAL,'Insufficient buyer volume')
    b.order('BTC',D(100),D('1E9'),purchase=D(1000))
    blocked('under five sale','Unresolved coin exit',lambda:b.order('BTC',D(100),D('1E9'),sale=D('.01')))
    blocked('thin sale','Unresolved coin exit',lambda:b.order('BTC',D(100),D('.1'),sale=b.units['BTC']))
    require(not b.pay(D(4000),{'BTC':D(200)}),'Unrealized gain released')
    b.order('BTC',D(110),D('1E9'),sale=b.units['BTC'])
    blocked('pending cash','Unsettled purchase',lambda:b.order('SPY',D(100),purchase=D(100)))
    blocked('pending distribution','Receivables withdrawn',lambda:b.pay(D(4000),{}))
    b.settle()
    paid=b.pay(D(4000),{})
    require(ZERO<paid<100 and b.funds>=INITIAL and not b.pay(D(4000),{}),'Reused realized gain')
    fake={k:[INITIAL]*9 for k in ADVISERS}
    require(top_two(fake,6)[0]==[],'Funded nonpositive')
    fake['Mix'][6]+=1
    require(top_two(fake,6)[0]==['Mix'],'Wrong single leader')
    fake['QQQ'][6]+=1
    fake['AI'][6]+=1
    fake['Relative'][7]=D('1E9')
    require(top_two(fake,6)[0]==['QQQ','AI'],'Ties or future scores')
    return {'expected_rejections':rejected,'thin_buy_refused':True,'no_reuse':True,
            'no_unrealized_cash':True,'no_later_scores':True,'rank_ties_and_zero':True}


def main():
    original=json.loads((HOME/'Reconstruction.json').read_text())
    require(original['code']==expected_hashes(),'Independent files changed')
    lead=json.loads((LEAD/'Run.json').read_text())
    for file,sha in original['output'].items():
        require(digest((HOME/file).read_bytes())==sha,'Changed independent output')
    for file,meta in lead['files'].items():
        require(digest((LEAD/file).read_bytes())==meta['sha256'],'Changed lead output')
    freeze=json.loads((LEAD/'Freeze.json').read_text())
    for file,sha in freeze['hashes'].items():
        require(digest((LEAD/file).read_bytes())==sha,'Changed lead calculation')
    require(not lead['withheld'] and not original['failed'],'Unresolved scenario')
    counts=verify_replay()
    long_orders(counts)
    result=dict(lead={k:v['sha256'] for k,v in lead['files'].items()},independent=original['output'],
                checks=dict(checked),max_abs_difference={k:str(v) for k,v in max_diff.items()},
                adverse=adverse(),first_differences=unusual,comparison_script=digest((HOME/'check.py').read_bytes()))
    print(json.dumps(result,indent=2))
    require(not unusual,'Discrepancies. Withhold conclusion.')
    obj('Agreement.json',result)


if __name__=='__main__':
    main()
