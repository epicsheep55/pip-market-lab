"""Independent first-double review, using rational numbers and direct monthly identities."""
import csv, json, hashlib, sys
from datetime import date, timedelta, UTC, datetime
from pathlib import Path
from fractions import Fraction as F
from collections import defaultdict
from math import prod

D = Path(__file__).resolve().parent
P = D.parent
assert sys.version_info[:2] == (3,12) and __debug__ and sys.dont_write_bytecode
CAP = F(40000)
RATE = {'standard': F(1,2000), 'higher': F(1,500)}
fields = ('net change paid_dividends pending_dividends locked sale_due sale_fee '
          'buy_fees fee_if_exit open_gross').split()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen():
    body = json.loads((D/'Design.json').read_text())
    for name, h in body['files'].items():
        assert sha(D/name)==h, name
    raw = {}
    for s,h in json.loads((P/'Freeze.json').read_text())['files'].items():
        assert sha(P/s)==h, s
        if s.endswith('.csv'):
            with (P/s).open(encoding='utf-8-sig', newline='') as f:
                raw[s.removeprefix('../')]=list(csv.DictReader(f))
    return raw


def by(rows,*fields):
    tab = {tuple(r[s] for s in fields): r for r in rows}
    assert len(tab)==len(rows)
    return tab


def historical(raw):
    reg = by([r for r in raw['december_three/Register.csv'] if int(r['rank'])<=3], 'year','rank')
    assert set(reg)=={(str(y),str(i)) for y in range(2016,2026) for i in (1,2,3)}
    covers = by(raw['monthly_test/cash_dates/Coverage.csv'],'year','ticker')
    factors = by(raw['monthly_test/Factors.csv'],'year','ticker','month')
    yields = by(raw['monthly_test/Yields.csv'],'year','ticker','ex_date','pay_date')
    actions = by(raw['monthly_test/cash_dates/Action.csv'],'year','ticker','ex_date')
    assert (len(covers),len(factors),len(yields),len(actions))==(30,390,62,65)
    assert sum(r['source']=='month labels' for r in factors.values())==299
    exc = {(r['year'],r['ticker']) for r in raw['monthly_test/Reconcile.csv'] if r['outside_after_rounding']=='1'}
    assert exc=={('2022','DVN'),('2022','MRO')}
    bags = {}
    for yn in range(2016,2026):
        year = str(yn)
        rates = defaultdict(list)
        payouts = []
        for rk in '123':
            r = reg[year,rk]
            ticker = r['ticker']
            assert r['published']<r['start']<r['end']
            cov = covers.pop((year,ticker))
            acts = sorted((ex, a) for (y,k,ex),a in actions.items() if y==year and k==ticker)
            def split(day):
                return prod(int(a['split_factor']) for ex,a in acts if ex<=day)
            assert split(r['end'])==int(cov['end_shares_per_entry_share'])
            totals = []
            basis = set()
            for ex,a in acts:
                assert r['start']<ex<=r['end']
                per_share = F(a['cash_per_share'])
                if per_share==0:
                    assert int(a['split_factor'])>1 and not a['pay_date']
                    continue
                paid = a['pay_date']
                assert ex<=paid
                ratio = F(yields.pop((year,ticker,ex,paid))['yield_on_entry'])
                adjusted = per_share * split(ex)
                totals.append(adjusted)
                entry = round(adjusted*100/ratio)
                basis.add(entry)
                assert abs(ratio - adjusted*100/entry)<F(1,10**38)
                payouts.append((ex,paid,adjusted*100/entry))
            assert len(basis)<=1 and sum(totals)==F(cov['entitled_usd_per_entry_share'])
            assert len(totals)==int(cov['dividend_count'])
            for m in range(13):
                row = factors.pop((year,ticker,str(m)))
                day = row['day']
                value = F(row['price_factor'])
                assert value>0
                assert day==r['start'] and value==1 if m==0 else day[:7]==f'{year}-{m:02d}'
                if m==12:
                    assert day==r['end']
                if basis:
                    raw_cents = value*next(iter(basis))/split(day)
                    assert abs(raw_cents-round(raw_cents))<F(1,10**32)
                rates[day].append(value)
        assert len(rates)==13 and all(len(v)==3 for v in rates.values())
        bags[yn] = dict(sorted(rates.items())[1:]), payouts
    assert not (factors or covers or yields)
    return bags


def latest(raw):
    key = 'carry_through_nov/'
    selected = by(raw['article_extension/Selection.csv'],'rank')
    names = tuple(selected[r,]['ticker'] for r in '123')
    assert names==('SNDK','WDC','MU')
    assert all(selected[r,]['publication_utc'][:10]<'2025-12-31' for r in '123')
    cents = {}
    original = raw['article_extension/Funds.csv']
    later = raw[key+'Funds.csv']
    assert len(original)==9 and len(later)==4
    for row in by(original+later,'session','fund').values():
        for t in names:
            n, value = int(row[t+'_units']), int(row[t+'_USD'])
            assert n>0 and value>0
            q = round(F(value*100,n))
            assert abs(n*q-100*value) <= (54 if row['fund'].startswith('Gotham') else 50)
            assert cents.setdefault((row['session'],t),q)==q
    assert len(cents)==33
    v = by(raw[key+'Marks.csv'],'session','ticker')
    w = by(raw[key+'crosscheck/Marks.csv'],'session','ticker')
    assert len(v)==15 and set(v)==set(w)
    for k,r in v.items():
        q = F(r['close'])*100
        assert q>0 and q.denominator==1 and q==F(w[k]['close'])*100
        assert cents.setdefault(k,q)==q
    assert len(cents)==36
    ent = {}
    for rows in [raw['article_extension/Dividends.csv'],raw[key+'capital/Events.csv']]:
        for k,row in by(rows,'ticker','ex').items():
            part = (row['pay'],F(row['amount']),int(row.get('split','1')))
            assert ent.setdefault(k,part)==part
    assert len(ent)==8 and ent.pop(('SNDK','2026-11-20'))==('',0,8)
    start = '2025-12-31'
    payouts = [(ex,pay,amt*100/cents[start,t]) for (t,ex),(pay,amt,fac) in ent.items()
               if start<ex<=pay and fac==1 and amt>0]
    assert len(payouts)==6
    days = sorted({d for d,t in cents if d!=start})
    assert [d[:7] for d in days]==[f'2026-{i:02d}' for i in range(1,12)]
    def factor(d,t):
        unit_count = 8 if d>='2026-11-20' and t=='SNDK' else 1
        return F(unit_count*cents[d,t],cents[start,t])
    return {d:[factor(d,t) for t in names] for d in days}, payouts


def settlement(d, archive):
    if not d:
        return ''
    if d in archive:
        return archive[d]
    if d[:4]=='2026':
        dt = date.fromisoformat(d)+timedelta(1)
        while dt.weekday()>=5:
            dt+=timedelta(1)
        return dt.isoformat()
    return 'T+' + ('3' if d<'2017-09-05' else '2' if d<'2024-05-28' else '1')


def run(prices, events, rate, n, policy, archive):
    # Price a static basket first. An eligible order date depends only on the first hit.
    dts = list(prices)[:n]
    assert len(dts)==n and dts==sorted(set(dts))
    buy = (CAP-3)/(3*(1+rate))
    assert buy>=25 and F(8-3)/(3*(1+rate))<25
    legs = {d:[buy*v for v in prices[d]] for d in dts}
    assert all(len(v)==3 and min(v)>0 for v in legs.values())
    gross = {d:sum(v) for d,v in legs.items()}
    def dist(d,execution):
        paid=due=F(0)
        for ex,pay,ratio in events:
            if ex<=d:
                amount = ratio*buy/(2 if execution and execution<ex else 1)
                if pay<=d:
                    paid+=amount
                else:
                    due+=amount
        return paid,due
    def net(x):
        return x*(1-rate)-3
    first = next((i for i,d in enumerate(dts) if net(gross[d])+dist(d,'')[0]>=2*CAP),None)
    signal = dts[first] if first is not None else ''
    sale = ''
    if policy=='half' and first is not None and first+2<n and min(legs[dts[first+1]])>=50:
        sale = dts[first+1]
    receipts = net(gross[sale]/2) if sale else F(0)
    lockday = settlement(sale,archive)
    prev = CAP
    months = {}
    for d in dts:
        taken = bool(sale and d>=sale)
        residual = gross[d]/(2 if taken else 1)
        paid,due = dist(d,sale)
        # Total via residual plus half-sale receipt. Reconcile with today’s cash and positions.
        value = net(residual)+paid+(receipts if taken else 0)
        locked = receipts if sale and sale<d else F(0)
        if d==dts[-1]:
            assert min(legs[d])/(2 if taken else 1)>=25
            sold,opened = residual,F(0)
        elif d==sale:
            sold,opened = residual,residual
        else:
            sold,opened = F(0),residual
        sale_due = net(sold) if sold else F(0)
        cost = sold-sale_due
        hypothetical = opened-net(opened) if opened else F(0)
        buy_cost = CAP-3*buy if d==dts[0] else F(0)
        assert value==locked+paid+sale_due+opened-hypothetical
        assert not (d==sale and locked)
        months[d] = dict(zip(fields,[value,value-prev,paid,due,locked,sale_due,cost,buy_cost,hypothetical,opened],strict=True))
        prev=value
    changes = [v['change'] for v in months.values()]
    assert sum(changes)==prev-CAP
    summary=dict(first=signal, sale=sale, settle=lockday, final_settle=settlement(dts[-1],archive),
                 net=prev, gain=prev-CAP, recovered=receipts, shortfall=max(0,CAP-receipts),
                 realized=receipts-CAP/2 if sale else F(0), fees=sum(v['buy_fees']+v['sale_fee'] for v in months.values()),
                 hits=sum(x>=4000 for x in changes), losses=sum(x<0 for x in changes),
                 worst=min(changes), june=months[dts[5]]['net'] if n>=6 else F(0))
    return months,summary


def trials(raw):
    # Separate failures for price completeness, duplicates, actions, basis and cross-source conflict.
    trial = []
    for name,builder,alt in [
        ('monthly_test/Factors.csv',historical,lambda z:z[1:]),
        ('monthly_test/Factors.csv',historical,lambda z:z+[z[1]]),
        ('monthly_test/Yields.csv',historical,lambda z:z[1:]),
        ('monthly_test/cash_dates/Action.csv',historical,lambda z:[r for r in z if r['ticker']!='PANW']),
        ('monthly_test/cash_dates/Coverage.csv',historical,lambda z:[dict(r,end_shares_per_entry_share='1') if r['ticker']=='PANW' else r for r in z]),
        ('article_extension/Funds.csv',latest,lambda z:z[1:]),
        ('carry_through_nov/Marks.csv',latest,lambda z:z[:-1]),
        ('carry_through_nov/crosscheck/Marks.csv',latest,lambda z:z[:-1]+[dict(z[-1],close='0.01')]),
        ('carry_through_nov/capital/Events.csv',latest,lambda z:z[:-1]+[dict(z[-1],split='1')]),
        ('carry_through_nov/capital/Events.csv',latest,lambda z:[dict(z[0],amount='0.01')]+z[1:])
    ]:
        try:
            builder({**raw,name:alt(raw[name])})
        except (KeyError,ValueError,AssertionError):
            trial.append(name)
        else:
            raise AssertionError(name)
    # Synthetic calendar only. Hit exactly $80,000. Reverse before the sale.
    r = RATE['standard']
    x = (CAP-3)/(3*(1+r))
    at = (2*CAP+3)/((1-r)*3*x)
    dates = [f'2026-{i:02d}-27' for i in range(1,6)]
    def path(values,events=()):
        data = {d:[F(v)]*3 if not isinstance(v,list) else v for d,v in zip(dates,values)}
        return run(data,events,r,len(values),'half',{})
    data, s = path([at,1,4,3,2],[(dates[1],dates[2],F(1,100)),(dates[2],dates[2],F(1,100))])
    assert s['sale']==dates[1] and s['recovered']<CAP and s['shortfall']>0
    assert data[dates[1]]['pending_dividends']==x/100 and data[dates[1]]['paid_dividends']==0
    assert data[dates[2]]['paid_dividends']==3*x/200 and data[dates[2]]['locked']==s['recovered']
    assert data[dates[1]]['sale_due']==s['recovered'] and data[dates[1]]['locked']==0
    assert path([at,1,1])[1]['sale']==dates[1]
    assert path([1,at,1])[1]['sale']==''
    assert path([1,1,at])[1]['sale']==''
    assert path([at,[F(49)/x,F(2),F(2)],4,4,4])[1]['sale']==''
    assert path([at,[F(50)/x,F(2),F(2)],4,4,4])[1]['sale']==dates[1]
    assert path([at-F(1,10**9),1,1],[(dates[0],dates[2],F(1,100))])[1]['first']==''
    return len(trial)


def calculate():
    raw = frozen()
    cases = historical(raw)
    cases[2026]=latest(raw)
    dates = {}
    for r in raw['monthly_test/Settlement.csv']:
        assert dates.setdefault(r['sale'],r['settlement'])==r['settlement']>r['sale']
    ledger,results = {},{}
    for y,(values,dividends) in cases.items():
        for n in range(11,len(values)+1):
            for cost,rate in RATE.items():
                for policy in ('hold','half'):
                    key = str(y),str(n),cost,policy
                    months,s = run(values,dividends,rate,n,policy,dates)
                    results[key]=s
                    ledger.update({(*key,d):v for d,v in months.items()})
    assert len(ledger)==964 and len(results)==84
    earlier = [r for r in raw['carry_through_nov/Months.csv'] if r['case']=='carry']
    assert len(earlier)==22
    for r in earlier:
        rec=ledger['2026','11',r['cost'],'hold',r['session']]
        for src,dst in [('net','net'),('change','change'),('cumulative_cash','paid_dividends'),('pending_excluded','pending_dividends')]:
            assert abs(rec[dst]-F(r[src]))<=F(1,200)
    ntests=trials(raw)
    return ledger,results,ntests


if __name__=='__main__':
    if sys.argv[1:]==['--seal']:
        with (D/'Design.json').open('x',encoding='utf8') as f:
            json.dump({'utc':datetime.now(UTC).isoformat(),'files':{s:sha(D/s) for s in ('independent.py','../Freeze.json')}},f,indent=2)
            f.write('\n')
    else:
        ledger,out,tests=calculate()
        print(len(ledger), 'months,',len(out),'policy runs,',tests,'missing or conflicting inputs refused')
        for k,s in out.items():
            if k[3]=='half' and s['first']:
                print(k,{a:(float(b) if isinstance(b,F) else b) for a,b in s.items()})
