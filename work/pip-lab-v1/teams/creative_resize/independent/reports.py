"""Additional reporting columns checked after the independent numerical seal."""
from collections import Counter
from datetime import date
from itertools import product
import json
from controls import identity, groups, lot_key
from panel import ORIGINAL, TICKERS, DAY, verified, require, ranking, panel
from replay import WINDOWS, FEES, SIZES, INITIAL, credit


def held(prices):
    for window,cost,slip,stake in product(WINDOWS,FEES,(0,15),(620000,420000)):
        first,last = WINDOWS[window]
        start = first + DAY*((-first.weekday())%7)
        rates,fixed = FEES[cost]
        pairs = [(prices[t][last].close,prices[t][start].opening) for t in ('BTC','BNB','ETH')]
        gross = sum(stake*q//p - stake for q,p in pairs)
        net = sum(credit(stake,q,p,rates,slip)-stake-fixed for q,p in pairs)
        yield dict(window=window,cost=cost,haircut=slip,stake=stake,entry=str(start),exit=str(last),
                   gross=gross,net=net,final=INITIAL+net)


def details(source):
    prices = panel()
    holds = list(held(prices))
    passive = {(r['window'],r['cost'],r['haircut'],r['stake']):r['final'] for r in holds}
    stamp = json.loads(verified('Computed.json',ORIGINAL))['Accounts.json']
    ref = {(r['window'],r['cost'],r['mode']):r['final']
           for r in json.loads(verified('Accounts.json',stamp)) if not r['excluded']}
    summaries = {identity(r):r for r in source['accounts']}
    trades, refusals = groups(source['sales']), groups(source['declined'])
    years, assets = [], []
    for key,account in summaries.items():
        window,cost,mode,omit,hc = key
        start,finish = WINDOWS[window]
        fixed = FEES[cost][1]
        reviews = sum((start+i*DAY).weekday()==0 for i in range((finish-start).days-5))
        sales = trades[key]
        events = []
        for row in sales:
            sym = row['ticker']
            first = date.fromisoformat(row['entry'])
            sale = date.fromisoformat(row['exit'])
            p = prices[sym][first].opening
            q = prices[sym][sale]
            if row['reason'] == 'stop':
                num,den = 85,100
            else:
                num,den = (q.close if row['reason']=='end' else q.opening), p
            minimum = 1000000 if sym == 'DOGE' else 5000000
            row.update(num=num,den=den,floor=minimum,buy_below=int(row['stake'] < minimum),
                       sale_below=int(row['stake']*num < minimum*den))
            rank = ranking(prices,first,omit).index(sym)
            require(rank < 3, 'entry not in first three')
            events.append((first,1,rank,row))
            events.append((sale,0 if row['reason'] in ('gap','rank') else 2,row['sequence'],row))
        free = settled = INITIAL
        for _,kind,_,row in sorted(events):
            if kind == 1:
                ceiling = min(820000,settled//10,free)
                row.update(entry_free=free,entry_settled=settled,limit=ceiling)
                free -= row['stake']+fixed
            else:
                free += row['credit']
                settled += row['net']
                require(free == row['cash'] and settled == row['realized'], 'event order')
        denied = refusals[key]
        for r in denied:
            require(mode == 'Fixed62', 'new denial requires explicit inventory')
            positions,remainder = divmod(r['settled']-r['free'],620000+fixed)
            require(remainder==0 and 0<=positions<3,'incorrect inventory')
            available = min(r['free'],r['settled']//10,820000)
            r.update(positions=positions,available=available,short=r['required']-available)
        best = max(sales,key=lambda s:s['net'])
        account.update(outlay=sum(r['stake']+fixed for r in sales),credited=sum(r['credit'] for r in sales),
            variable_drag=account['fees']-account['fixed'],reviews=reviews,
            first_refusal=denied[0]['date'] if denied else None,
            last_refusal=denied[-1]['date'] if denied else None,
            best_net=best['net'],best_symbol=best['ticker'],best_exit=best['exit'],
            buy_below=sum(r['buy_below'] for r in sales),sale_below=sum(r['sale_below'] for r in sales),
            gap_stops=sum(r['reason']=='gap' for r in sales),
            beyond_stop=sum(20*r['net'] < -3*r['stake'] for r in sales),
            hold62=passive[window,cost,hc,620000] if not omit else None,
            hold42=passive[window,cost,hc,420000] if not omit else None,
            source_replace=ref[window,cost,'Replace'] if not omit and not hc else None,
            source_btc=ref[window,cost,'BTC'] if not omit and not hc else None)
        if not omit:
            common = dict(window=window,cost=cost,mode=mode,haircut=hc)
            for symbol in TICKERS:
                selected = [r for r in sales if r['ticker']==symbol]
                assets.append(dict(**common,ticker=symbol,net=sum(r['net'] for r in selected),sales=len(selected)))
            for year in range(start.year,finish.year+1):
                selected = [r for r in sales if r['exit'].startswith(str(year))]
                years.append(dict(**common,year=year,sales=len(selected),gross=sum(t['gross'] for t in selected),
                                  fees=sum(t['costs'] for t in selected),net=sum(t['net'] for t in selected),
                                  denials=sum(r['date'].startswith(str(year)) for r in denied)))
    return dict(assets=assets,years=years,holds=holds,effects=list(effects(trades,summaries)),
                screens=list(screens(summaries)))


def schedule():
    for w,c,h in product(WINDOWS,FEES,(0,15)):
        for old,new in [('Fixed62','Flexible'),('Fixed42','Flexible'),('Fixed62','Fixed42')]:
            yield 'size',(w,c,old,'',h),(w,c,new,'',h)
    for w,m in product(WINDOWS,SIZES):
        for h in (0,15):
            yield 'stress',(w,'standard',m,'',h),(w,'stress',m,'',h)
        for c in FEES:
            yield 'adverse',(w,c,m,'',0),(w,c,m,'',15)


def effects(trades, summaries):
    # Use a bridge repriced with new fees and original lots. Differences
    # between bridge and final schedule are changes in exposure or size.
    def values(r, key):
        cost,haircut = key[1],key[4]
        rate,fixed = FEES[cost]
        after_cost = credit(r['stake'],r['num'],r['den'],rate,haircut)-r['stake']-fixed
        return (r['gross'],fixed,r['gross']-fixed-after_cost,after_cost)
    def subtract(x,y):
        return tuple(a-b for a,b in zip(x,y,strict=True))
    def sum_vector(iterable):
        rows = list(iterable)
        return tuple(sum(v[i] for v in rows) for i in range(4))
    for family,a,b in schedule():
        original = {lot_key(r):r for r in trades[a]}
        actual = {lot_key(r):r for r in trades[b]}
        previous = {k:values(r,a) for k,r in original.items()}
        bridge = {k:values(r,b) for k,r in original.items()}
        current = {k:values(r,b) for k,r in actual.items()}
        common = set(previous) & set(current)
        extra = set(current) - common
        lost = set(previous) - common
        direct = sum_vector(subtract(bridge[k],previous[k]) for k in original)
        shared = sum_vector(subtract(current[k],bridge[k]) for k in common)
        added = sum_vector(current[k] for k in extra)
        removed = sum_vector(tuple(-v for v in bridge[k]) for k in lost)
        change = subtract(sum_vector(current.values()),sum_vector(previous.values()))
        require(sum_vector([direct,shared,added,removed])==change,'attribution bridge')
        usd = INITIAL+sum_vector(bridge.values())[-1]
        before,after = summaries[a]['final'],summaries[b]['final']
        require(after-before == change[-1],'comparison endpoints')
        best = max([0]+[current[k][-1] for k in extra])
        result = dict(family=family,window=a[0],from_cost=a[1],to_cost=b[1],from_mode=a[2],to_mode=b[2],
                      from_haircut=a[4],to_haircut=b[4],from_sales=len(previous),to_sales=len(current),
                      common=len(common),resized=sum(original[k]['stake']!=actual[k]['stake'] for k in common),
                      added=len(extra),removed=len(lost),from_final=before,to_final=after,
                      add_wins=sum(current[k][-1]>0 for k in extra),add_best=best,
                      same_lots_new_cost=usd,feedback_net=after-usd,extra_except_best=added[-1]-best)
        for label,vector in [('direct',direct),('shared',shared),('added',added),('removed',removed),('delta',change)]:
            result.update({label+'_'+k:v for k,v in zip(('gross','fixed','variable','net'),vector,strict=True)})
        yield result


def screens(accounts):
    for w,c,m in product(WINDOWS,FEES,SIZES):
        main = accounts[w,c,m,'',0]
        adverse = accounts[w,c,m,'',15]
        omit = [accounts[w,c,m,s,0] for s in TICKERS]
        worst = min(omit,key=lambda r:r['final'])
        best = max(omit,key=lambda r:r['final'])
        others = [accounts[w,c,k,'',0] for k in SIZES if k != m]
        cash = main['final']
        passes = dict(hundred=main['sales'] >= 100,above_cash=cash > INITIAL,above_hold=cash>main['hold62'],
                      above_matched=cash > main['hold42' if m=='Fixed42' else 'hold62'],
                      above_source_replace=cash>main['source_replace'],after_best=main['without_best']>0,
                      after_year=main['without_year']>0,robust_omissions=worst['final']>INITIAL,
                      leads_both=all(cash>r['final'] for r in others),
                      drawdown_no_larger=all(main['drawdown_pct']<=r['drawdown_pct'] for r in others),
                      above_cash_adverse=adverse['final']>INITIAL)
        yield dict(window=w,cost=c,mode=m,final=cash,worst_exclusion=worst['excluded'],worst_final=worst['final'],
                   best_exclusion=best['excluded'],best_final=best['final'],
                   positive_omissions=sum(r['final']>INITIAL for r in omit),
                   above_cash_and_100=sum(r['final']>INITIAL and r['sales']>=100 for r in omit),
                   **{k:int(v) for k,v in passes.items()},all_screens=int(all(passes.values())))
