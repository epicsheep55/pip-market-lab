"""Review an already filtered set of prices with the two independent, frozen readers."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction
import runpy

ROOT=Path(__file__).resolve().parents[2]
def require(condition,detail):
    if not condition:
        raise ValueError(detail)
def reviewer(file,expected):
    path=ROOT/file
    require(sha256(path.read_bytes()).hexdigest()==expected,'reviewer changed')
    return runpy.run_path(str(path))
ROUTE=reviewer('routing/yearend/identity.py','e007c2c000ae3ebcb392094572c0d82022214844a4f60ce642042e69c38615dc')
COST=reviewer('costs/yearend/score.py','a241acb5ac561e4b476244f9671c1cca8abc5ad493a37a14a17bb46cabd85895')
def eligible(record):
    return {row['symbol']:{k:row[k] for k in ('bid','ask','source_utc')}
            for row in record['panel']['rows'] if row['status']=='research price'}

def canonical(t):
    return t[:-6]+'Z' if isinstance(t,str) and t.endswith('+00:00') else t
def nanos(t):
    return ROUTE['_ns'](canonical(t))
def check_prices(raw,review):
    prices=eligible(review)
    quotes=raw['quote_page']['quotes']
    require(set(raw['symbols'])==ROUTE['PANEL'] and quotes.keys()<=ROUTE['PANEL'],'symbols')
    require(len(review['panel']['rows'])==21 and {r['symbol'] for r in review['panel']['rows']}==ROUTE['PANEL'],'price roster')
    official=set()
    for name in quotes.keys() & ROUTE['CORE']:
        q=quotes[name]
        if any(q.get(key,want)!=want for key,want in {'S':name,'symbol':name,'currency':'USD',
                 'feed':'iex','country':'US','primary':'XNAS','venue':'IEX'}.items()):
            continue
        if [q.get(k) for k in ('z','ax','bx','c')]!=['C','V','V',['R']]:continue
        if any(type(q.get(k)) is not int or not 0<q[k]<=10**9 for k in ('bs','as')):continue
        if any(type(q.get(k)) not in (float,int) for k in ('bp','ap')):continue
        try:
            ask,bid=Fraction(str(q['ap'])),Fraction(str(q['bp']))
            instant=nanos(q['t'])
        except (ValueError,KeyError,ArithmeticError,TypeError):continue
        if not 0<=nanos(raw['seen'])-instant<=5*10**9:continue
        if not Fraction(1,10**6)<=bid<ask<=10**7 or any((p*10**10).denominator!=1 for p in (bid,ask)):continue
        if 20000*(ask-bid)>25*(ask+bid):continue
        official.add(name)
        require(name in prices and nanos(prices[name]['source_utc'])==instant and
                (Fraction(prices[name]['bid']),Fraction(prices[name]['ask']))==(bid,ask),'mismatched quote')
    require(set(prices)==official and len(official)==review['panel']['research_prices'],'eligible prices')
    return prices

def check_first(raw,review):
    prices=check_prices(raw,review)
    source=raw['news_page']
    copy={'news':[dict(row,created_at=canonical(row['created_at']),updated_at=canonical(row['updated_at']))
                  for row in source['news']],'more':source['more']}
    found=ROUTE['choose'](copy,prices,canonical(raw['news_seen']),set(raw['symbols'])-{'TEVA','SPY','VNQ'})
    sel=review['selection']
    require((sel['news'],sel['control'])==(found or (None,None)),'issuer selection')
    require((found is not None)==(sel['reason']=='paired'),'pairing reason')
    fixed={'AAPL','AMZN','GOOGL','NVDA'}
    require(set(review['holdings'])==fixed.union(found or ()),'unplanned name')
    locked={}
    for name,entry in review['holdings'].items():
        if name not in prices:
            require(entry==dict(size=0,status='no price'),'nonprice')
            continue
        q=raw['quote_page']['quotes'][name]
        require(Fraction(str(q['ap']))==Fraction(prices[name]['ask']),'ask')
        held=COST['lock'](name,prices[name]['ask'],q['as'])
        require((entry['size'],entry['ask'],entry['available'])==(held.size,held.ask,held.ask_size),'quantity')
        locked[name]=held
    return locked

def check_final(raw,review,later,second,outcome):
    held=check_first(raw,review)
    require(outcome['orders']==outcome['qualifying_eight_trades']==0 and outcome['eight']=='8.00','budget')
    require(outcome['results'].keys()==review['holdings'].keys(),'result symbols')
    require((outcome['tagged'],outcome['control'])==(review['selection']['news'],review['selection']['control']),'changed choice')
    require(outcome['selection']==review['selection']['reason'],'pair reason')
    require(outcome['fixed']==['AAPL','AMZN','GOOGL','NVDA'],'fixed selection')
    require(outcome['overlap']==sorted({outcome['tagged'],outcome['control']}.intersection(outcome['fixed'])),'overlap')
    require(outcome['per_account']=='40000' and outcome['allowed_budget']=='4000','other budgets')
    require((later is not None)==(second is not None),'missing record')
    prices=check_prices(later,second) if second is not None else {}
    elapsed=nanos(later['seen'])-nanos(raw['seen']) if later is not None else None
    require(outcome['elapsed_ns']==elapsed and (elapsed is None or 297*60*10**9<=elapsed<=303*60*10**9),'interval')
    tested=missing=unpriced=priced=0
    pct={}
    for name,row in outcome['results'].items():
        if name not in held:
            require(row['status']=='no_entry' and row['size']==0 and row['account']=='40000' and row['net'] is None,'no quote')
            missing+=1
            continue
        ask=held[name]
        q=prices.get(name)
        bid=q['bid'] if q else None
        units=later['quote_page']['quotes'][name]['bs'] if q else None
        independent=COST['finish'](ask,name if q else None,bid,units)
        require(independent['size']==row['size'],'changed shares')
        state=independent['status']
        if state=='no_entry':
            require(row['status']==state and row['net'] is None and row['account']=='40000','zero size')
            missing+=1
            continue
        require((row['bid'],row['bid_units'],row['ask'])==(bid,units,ask.ask),'changed bid or ask')
        if state=='closed':
            require(row['status']=='priced','misreported closing')
            priced+=1
        else:
            require(row['status']==('insufficient bid' if q else 'missing bid'),'missing exit reason')
            unpriced+=1
        pct[name]={}
        for b,ref in independent['cases'].items():
            o=row['cases'][b]
            for a,c in [('debit','opening_debit'),('entry_fee','entry_fee'),('idle','idle_cash'),
                        ('gross','gross'),('exit_fee','exit_fee'),('total_fees','fees'),
                        ('net','net'),('portfolio','ending_cash'),('ratio','return_pct_ratio')]:
                require(o[a]==ref[c],f'{name} {b} {a}')
                tested+=1
            if state=='closed':
                require(Fraction(o['recovery'])==Fraction(ref['sale_value'])-Fraction(ref['exit_fee']),'recovery')
                pct[name][b]=Fraction(*ref['return_pct_ratio'])
                require(abs(Fraction(o['return_pct'])-pct[name][b])<=Fraction(1,2*10**18),'percent')
            else:
                require(o['recovery'] is None and o['return_pct'] is None,'unknown proceeds')
            tested+=2
    a,b=outcome['tagged'],outcome['control']
    diff=outcome['tagged_minus_control_pp']
    if pct.get(a) and pct.get(b):
        for k in ('0','5','20'):
            require(abs(Fraction(diff[k])-pct[a][k]+pct[b][k])<=Fraction(1,2*10**18),'comparison')
    else:require(diff is None,'incomplete comparison')
    require(sum(bool(pct.get(k)) for k in ('AAPL','AMZN','GOOGL','NVDA'))==outcome['fixed_priced'],'coverage')
    return dict(covered=priced,missing_entry=missing,missing_sale=unpriced,
                field_comparisons=tested,original_choice=True,qualifying_sales=0,orders=0)
