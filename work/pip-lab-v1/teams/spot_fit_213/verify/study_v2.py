"""Signed offline snapshot check. Use Python 3.12 -B -I -S."""
import sys, json, hashlib
from fractions import Fraction as F
from pathlib import Path
from datetime import datetime, UTC
from email.utils import parsedate_to_datetime
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base))
from math_check import Market,check,down,fixtures,calendar,TOL,COINS
from reference import sha,read,encode,decimal,saved
parent=base.parent
records=['kucoin_rules','kucoin_quotes','kucoin_usdt','kraken_rules','kraken_quotes']
inputs=['../'+r+'.json' for r in records]+['../Plan.md','../Freeze.json','../../price_room/Sales.csv','Method.md','Scope.md','reference.py','Baseline.json','math_check.py','study.py','Seal.json','Disproof.md','study_v2.py']

def rendered(obj):
    if isinstance(obj,dict):
        return {k:rendered(v) for k,v in obj.items()}
    if isinstance(obj,list):
        return [rendered(v) for v in obj]
    if isinstance(obj,F):
        value=decimal(obj,20)
        assert F(value)==obj, obj
        return value.rstrip('0').rstrip('.') or '0'
    return obj

def prepare():
    lock=read(parent/'Freeze.json')
    for n,h in lock['inputs'].items():
        assert sha(parent/n)==h
    initial=datetime.fromisoformat(lock['at'])
    obs={}
    for key in records:
        row=read(parent/(key+'.json'))
        assert row['status']==200 and row['method']=='GET'
        assert row['url'].startswith(('https://api.kucoin.com/api/','https://api.kraken.com/0/public/'))
        if key=='kraken_rules':
            assert 'country_code=IL' in row['url']
        begin=datetime.fromisoformat(row['start'])
        end=datetime.fromisoformat(row['end'])
        assert initial<=begin<=end
        assert abs((end-parsedate_to_datetime(row['date'])).total_seconds())<300
        if 'time' in row:
            assert abs(end.timestamp()-row['time']/1000)<300
        obs[key]=row['items']
    return obs

def venues(d):
    ku={r['baseCurrency']:r for r in d['kucoin_rules']}
    kt={r['symbol'].removesuffix('-USDT'):r for r in d['kucoin_quotes']}
    assert set(ku)==set(kt)==set(COINS) and len(d['kucoin_rules'])==len(d['kucoin_quotes'])==7
    K={}
    for s,r in ku.items():
        t=kt[s]
        assert r['symbol']==t['symbol']==s+'-USDT' and r['feeCurrency']==r['quoteCurrency']=='USDT'
        assert F(t['takerCoefficient'])==F(r['takerFeeCoefficient'])==1
        assert r['feeCategory']==1 and not r['callauctionIsEnabled']
        K[s]=Market(F(t['sell']),F(t['buy']),F(t['last']),F(r['priceIncrement']),
                    F(r['baseIncrement']),F(t['takerFeeRate']),F(r['minFunds']),F(r['baseMinSize']),
                    F(r['quoteIncrement']),F(r['quoteMinSize']),F(r['quoteMaxSize']),F(r['baseMaxSize']),
                    F(t['bestAskSize']),F(t['bestBidSize']),r['enableTrading'])
    R={}
    assert set(d['kraken_rules'])==set(d['kraken_quotes'])
    for pair,r in d['kraken_rules'].items():
        t=d['kraken_quotes'][pair]
        assert pair.endswith('USDT') and pair==r['altname'] and r['quote']=='USDT'
        c=pair.removesuffix('USDT')
        s='BTC' if c=='XBT' else c
        assert r['wsname']==c+'/USDT' and s in COINS
        assert r['fees']==[] and r['lot_multiplier']==1
        R[s]=Market(F(t['a'][0]),F(t['b'][0]),F(t['c'][0]),F(r['tick_size']),
                    F(r['lot_multiplier'],10**r['lot_decimals']),F('0.008'),F(r['costmin']),F(r['ordermin']),
                    active=(r['status']=='online'))
    return {'KuCoin':K,'Kraken':R}

def transfers(chains):
    enabled=[x for x in chains if x['isWithdrawEnabled']]
    assert len(set(c['chainId'] for c in chains))==len(chains)
    for chain in enabled:
        assert F(chain['withdrawFeeRate'])>=0
        assert chain['withdrawMinFee']==chain['withdrawalMinFee']
        assert chain['withdrawMinSize']==chain['withdrawalMinSize']
    minimum=min(F(x['withdrawMinFee']) for x in enabled)
    return {'rates_above_zero':{c['chainId']:c['withdrawFeeRate'] for c in enabled if F(c['withdrawFeeRate'])>0},'routes':len(chains),'active_withdraw':len(enabled),
            'active_deposit':sum(x['isDepositEnabled'] for x in chains),
            'deposit_min_missing':sum(x['depositMinSize'] is None for x in chains),
            'lowest_withdrawal_fee_active':minimum,
            'cheapest_public_minima':[x['chainId'] for x in enabled if F(x['withdrawMinFee'])==minimum],
            'disabled':[x['chainId'] for x in chains if not x['isWithdrawEnabled']],
            'min_withdrawal_over_8':[x['chainId'] for x in enabled if F(x['withdrawMinSize'])>8]}

def calc():
    d=prepare()
    sums={'loss_limit':TOL,'transfer_checks':transfers(d['kucoin_usdt'])}
    ledger={}
    for venue,markets in venues(d).items():
        ledger[venue]={}
        results={}
        rates={}
        for asset in COINS:
            if asset not in markets:
                results[asset]={'missing':True}
                continue
            m=markets[asset]
            rates[asset]=m.fee
            checks={}
            for cents in range(42,63):
                rec=check(m,cents)
                assert rec['loss']==rec['two_fees']+rec['spread_cost']
                if m.qstep:
                    lot=down(rec['funds']/m.ask,m.step)
                    assert lot<=rec['q']
                    rec['quote_units']=lot
                    rec['quote_units_differ']=lot!=rec['q']
                    rec['quote_ready']=rec['fund_gate'] and lot>=m.minqty and lot*rec['lower_last']>=m.minvalue
                checks[cents]=rec
            ledger[venue][asset]=checks
            first=lambda name: min((c for c,r in checks.items() if r[name]),default=None)
            counts=lambda name: sum(r[name] for r in checks.values())
            r=checks[62]
            results[asset]={'min_notional':m.minvalue,'base_floor':m.minqty,
                            'min_gross_without_fee':m.minqty*m.ask,
                            'min_outlay':m.minqty*m.ask*(1+m.fee),
                            'rate':m.fee,'first_ready_cents':first('model'),
                            'ready_count':counts('model'),'passes_all_sizes':counts('all_values')==21,
                            'q62':r['q'],'unspent62':r['left'],'loss62':r['loss'],
                            'loss_permitted62':r['budget_ok'],'lower_bid_value62':r['stress'],
                            'lower_last_value62':r['lastdrop'],'now_net62':r['sale'],
                            'lower_bid_net62':r['drop_sale'],'visible62':r['visible']}
            if m.qstep:
                results[asset].update(quote_gate_count=counts('fund_gate'),quote_ready_count=counts('quote_ready'),
                      quote_diff_count=counts('quote_units_differ'),quote_first_cents=first('quote_ready'))
        sums[venue]=dict(assets=results,calendar=calendar(rates),
                         available_pairs=len(markets),required_pairs=len(COINS),
                         market_size_passes=sum(x.get('ready_count',0) for x in results.values()),
                         planned_tests=len(COINS)*21)
    return rendered(sums),rendered(ledger)

def sealdata():
    return {'sha256':{key:sha(base/key) for key in inputs},'fixtures':fixtures(),'python':sys.version.split()[0]}

if __name__=='__main__':
    mode=sys.argv[1]
    seal=base/'Seal2.json'
    if mode=='seal':
        obj=sealdata()
        obj['at']=datetime.now(UTC).isoformat()
        saved(seal,obj,'save')
    elif mode in ['save','check']:
        lock=read(seal)
        lock.pop('at')
        assert sealdata()==lock
        summary,grid=calc()
        saved(base/'Summary.json',summary,mode)
        saved(base/'Grid.json',grid,mode)
    else:
        raise SystemExit('seal, save or check')

