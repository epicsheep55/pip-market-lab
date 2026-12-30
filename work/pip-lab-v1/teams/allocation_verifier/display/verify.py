"""Check the reviewed PIP-241 display. Offline. Writes only to this review folder."""
import csv,hashlib,json,re,runpy,sys,statistics
from decimal import Decimal as D
from pathlib import Path

HERE=Path(__file__).resolve().parent
MINE=HERE.parent
TEAMS=MINE.parent
LAB=TEAMS.parent
MAIN=LAB/'multi_asset'
PIN='95e35b1da83f57c27aa886f1904b02b197a61fe11c7db4afb902818b377a6ba9'
OLD='4ff792df666b2333fd2a22240942dd45763d2d441263eea4348b7e49321abe4b'
GEN='8493dac3e4f276e1c699671fc5dadc1f122bbf4c29efc0b02251a93b2fef349c'
OWN='2086d95ed2c19bbad63b99c462d5f1bf5f38d74b2957e4a1b5550661374e621b'
files={}

def sha(p):
    assert p.is_file() and p.stat().st_size and p.resolve().is_relative_to(LAB)
    d=hashlib.sha256(p.read_bytes()).hexdigest()
    k=p.relative_to(LAB).as_posix()
    assert files.setdefault(k,d)==d
    return d

def read(p):
    sha(p)
    return p.read_text(encoding='utf8')

def raw(p):return json.loads(read(p))

def rows(p):
    sha(p)
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def record(p,**fields):
    candidate=[r for r in rows(p) if fields.items()<=r.items()]
    assert len(candidate)==1,(p.name,fields)
    return candidate[0]

def money(x):
    return ('−' if D(x)<0 else '') + f'${abs(D(x)):,.2f}'

def dates(i):
    return f"{2016+i//12:04d}-{1+i%12:02d}"

def key(r):return tuple(r[x] for x in ('strategy','cost','mode'))

LABELS={
    'fixed_ai':'80% SPY, 10% NVDA, 10% GOOGL', 'spy':'S&P 500 fund SPY',
    'qqq':'Nasdaq-100 fund QQQ', 'cash':'Cash', 'blend':'Six teams sharing one account',
    'ai_growth':'SPY and two stocks with signals', 'index_trend':'SPY trend',
    'sectors_us':'US sectors', 'world_rotation':'Global rotation',
    'multi_stability':'Lower volatility mix', 'defensive_companies':'Defensive companies',
    'half_spy':'50% SPY target', 'core_growth':'80% stability, 20% growth',
    'spy_year':'SPY annual direction'
}

def verify_tables(md,acc,starts):
    blocks=[p for p in md.split('\n\n') if p.startswith('| Allocation |')]
    assert len(blocks)==3
    headers=['Allocation | Final cash | Gain per month | Worst drop | Losing months | $4k months | Complete sales',
             'Allocation | Higher costs | Worst year | Median year | Best year | Beat SPY',
             'Allocation | Total paid | Paid per month | Cash left | Gain per month | Full payments']
    tables=[]
    cells=0
    for block,header in zip(blocks,headers,strict=True):
        cols,sep,*data=block.splitlines()
        assert cols=='| '+header+' |' and sep.count('|')==cols.count('|')
        assert len(data)==14
        parsed=[[v.strip() for v in row.strip('|').split('|')] for row in data]
        body={name:vals for name,*vals in parsed}
        assert set(body)==set(LABELS.values())
        tables.append(body)
    by_first={(r['strategy'],r['start']):D(r['net']) for r in starts
              if r['mode']=='retain' and r['cost']=='standard'}
    assert len(by_first)==14*115
    for s,label in LABELS.items():
        v=acc[s,'standard','retain']
        assert (v['start'],v['end'],v['months'])==('2016-01','2026-06','126')
        opening=D(40000)
        cash=D(v['cash'])
        expected=[money(cash),money((cash-opening)/126),format(D(v['drawdown']),'.2%'),
                  v['loss_months'],v['goal_months'],v['closures']]
        amounts=[by_first[s,dates(i)] for i in range(115)]
        wins=sum(amounts[i]>by_first['spy',dates(i)] for i in range(115))
        stress=[money(acc[s,'stress','retain']['cash']),money(min(amounts)),
                money(statistics.median(amounts)),money(max(amounts)),str(wins)]
        v=acc[s,'standard','pay']
        cash,paid=D(v['cash']),D(v['paid'])
        pay=[money(paid),money(paid/126),money(cash),money((cash+paid-opening)/126),v['full_payouts']]
        for t,expect in zip(tables,(expected,stress,pay),strict=True):
            assert t[label]==expect,(label,t[label],expect)
            cells+=len(expect)
    assert cells==224
    return cells

def dates_and_accounts(md,acc,starts):
    assert len(starts)==9660 and len(acc)==96
    assert all(D(r['net'])<48000 and int(r['full_payouts'])<12 for r in starts)
    assert all(r['months']=='12' for r in starts)
    groups={}
    for r in starts:
        groups.setdefault(key(r),set()).add((r['start'],r['end']))
    assert len(groups)==14*3*2
    year_dates={(dates(i),dates(i+11)) for i in range(115)}
    assert sum(a.endswith('-01') for a,b in year_dates)==10
    assert all(v==year_dates for v in groups.values())
    best=max((r for r in starts if r['cost']=='standard'),key=lambda r:D(r['net']))
    assert key(best)==('qqq','standard','retain') and best['start']=='2020-04'
    assert f"QQQ from April 2020, up {money(best['net'])}" in md
    assert '115 monthly starts' in md and 'ten nonoverlapping calendar years' in md
    bound=rows(MINE/'scored/Hindsight.csv')
    assert len(bound)==115 and {(r['start'],r['end'])for r in bound}==year_dates
    assert 'at most '+money(max(D(r['max_cash']) for r in bound))+' from $40,000' in md
    first=next(r for r in starts if key(r)==('fixed_ai','standard','retain') and r['start']=='2025-05')
    rolled=record(MINE/'scored/Rolling.csv',strategy='fixed_ai',cost='standard',mode='retain',start='2025-05')
    assert rolled['end']==first['end']=='2026-04'
    assert f"May 2025 the continuing fixed mix started with {money(rolled['opening'])}. It gained {money(rolled['net'])} through April 2026." in md
    assert f"fresh $40,000 on those same dates the gain was {money(first['net'])}" in md
    main={k:r for (k,c,m),r in acc.items() if c=='standard' and m=='retain'}
    assert max(main,key=lambda k:D(main[k]['cash']))=='fixed_ai'
    assert 'January 2016 to June 2026' in md
    for s in ('fixed_ai','spy','qqq','blend'):
        assert ('reached '+money(main[s]['cash'])) in md
    fixed=main['fixed_ai']
    assert f"The {money(fixed['net'])} gain divided by 126 months comes to {money(D(fixed['net'])/126)}" in md
    assert f"after {money(main['blend']['fees'])} of assumed charges" in md
    assert f"was {D(main['blend']['drawdown']):.2%}, compared with {D(main['spy']['drawdown']):.2%} for SPY" in md
    assert int(main['blend']['closures'])>=100 and D(main['blend']['net'])<504000
    omitted=[r for k,r in acc.items() if k[0].startswith('skip_')]
    assert len(omitted)==12 and all(D(r['cash'])<D(acc['blend',r['cost'],'retain']['cash']) for r in omitted)
    correct=money(main['skip_ai_growth']['cash'])
    assert correct=='$80,359.37' and 'technology rule left '+correct in md
    assert '$80,359.40' in read(HERE/'FirstRead.txt') and '$80,359.40' not in md
    execs=record(MINE/'Execution.csv',strategy='blend',cost='standard',mode='retain')
    assert execs['fractional_adjusted_buys']==main['blend']['buys']==execs['buys']=='644'
    assert 'All 644 retained blend purchases used fractional adjusted units' in md
    assert 'In the retained account, passive SPY and QQQ kept their units.' in md
    assert 'fourth trading session' in md and 'liquidation in the payout test' in md
    for cost,flat,rate in [('standard','1','0.05%'),('stress','1','0.20%'),('lower','0.35','0.01%')]:
        assert '$'+flat+' plus '+rate in md
        for k,r in acc.items():
            if k[1]==cost:
                fees=(int(r['buys'])+int(r['sales']))*D(flat)+D(r['turnover'])*D(rate[:-1])/100
                assert abs(D(r['fees'])-fees)<D('0.00000001')

def linked_accounts(md):
    source=TEAMS/'stock_selection/results'
    stock={r['strategy']:D(r['cash']) for r in rows(source/'Accounts.csv')
           if r['start']=='2016-01' and r['months']=='126' and r['cost']=='standard' and r['mode']=='retain'}
    pairs=sorted([s for s in stock if '+' in s],key=lambda s:stock[s],reverse=True)
    assert len(pairs)==28 and len(set(n for s in pairs for n in s.split('+')))==8
    assert all('NVDA' in s for s in pairs[:7]) and pairs[0]=='GOOGL+NVDA'
    lost=(stock[pairs[0]]-stock['spy_no_nvda'])/(stock[pairs[0]]-stock['spy'])
    assert f"erased {lost:.1%} of the lead over SPY" in md
    assert f"ended with {money(stock['prior'])}" in md
    selection=record(source/'Signals.csv',key='prior',effective='2016-01-04')
    assert selection['direct']=='NVDA+GOOGL' and selection['signal']=='2015-12-31'
    holdings=raw(TEAMS/'companies/critic/Holdings.json')
    mix=holdings['scenarios']['B']
    assert holdings['as_of']=='2025-09-30' and D(mix['outcomes']['combined']['pct'])>20
    assert mix['allocations']=={'SPY':32000,'GOOGL':4000,'NVDA':4000,'cash':0}
    ledger=TEAMS/'us_actions/recent/Ledger.csv'
    case=record(ledger,path='mix',capital='40000',bp='5')
    spy=record(ledger,path='index',capital='40000',bp='5')
    assert case['start']==spy['start']=='2026-05-29' and case['end']==spy['end']=='2026-12-24'
    assert 'without rebalancing' in md and 'May 29 to December 24, 2026' in md
    assert f"loss of {money(-D(case['net']))} including {money(case['unpaid'])}" in md
    assert f"SPY lost {money(-D(spy['net']))}" in md and D(case['paid'])==0
    assert D(case['net'])==D(case['proceeds'])+D(case['unpaid'])-40000
    gaps=[r for r in rows(TEAMS/'us_actions/discrete/Withheld.csv') if r['period']=='year']
    assert len(set((r['start'],r['end']) for r in gaps))==132
    assert all(r['decision']=='withheld' and int(r['missing_closes'])>0 for r in gaps)
    monthly=[r for r in rows(TEAMS/'compound_pay/Months.csv') if r['start']=='2016-01' and key(r)==('fixed_ai','standard','delayed')]
    assert len(monthly)==126 and all(D(r['paid'])==0 for r in monthly[:96])
    assert max(D(r['closing']) for r in monthly[:95])<160000<=D(monthly[95]['closing'])
    paying=monthly[96:]
    assert all(D(r['paid'])==4000 for r in paying) and sum(D(r['gain'])>=4000 for r in paying)==13
    used=sum(D(r['paid'])-D(r['gain']) for r in paying)
    assert f"used ${used:,.0f} of accumulated wealth" in md
    assert '96 months, then paid $4,000 for 30 months. Thirteen' in md
    crypto=[r['month'] for r in rows(TEAMS/'one_portfolio/Months.csv') if
            (r['span'],r['policy'],r['cost'],r['mode'])==('Long','Mix','Base','Keep')]
    assert crypto==[dates(i) for i in range(48,126)] and 'begins in 2020' in md
    return {'annual_whole_share_windows_withheld':132,'company_pairs':len(pairs),
            'delayed_payout_months':len(paying),'hybrid_months':len(crypto)}

def receipts(md):
    assert sha(MINE/'Evidence.json')==OWN
    baseline=raw(MINE/'Evidence.json')
    signed=raw(MAIN/'results/Evidence.json')
    agreed=raw(MAIN/'Checked.json')
    assert agreed['review']==OWN and not agreed['unequal']
    assert agreed['evidence']==sha(MAIN/'results/Evidence.json')
    assert signed['frozen']==sha(MAIN/'Lock.json') and signed['frozen'] in md
    assert all(sha(LAB/name)==d for name,d in raw(MAIN/'Lock.json')['files'].items())
    assert all(sha(MAIN/'results'/name)==d for name,d in signed['digests'].items())
    assert all(sha(MINE/'scored'/name)==d['sha256'] for name,d in baseline['files'].items())
    check=raw(TEAMS/'daily_verifier/Preliminary.json')
    assert check['comparison_sha256']==baseline['source'] and check['values_matched']==69648
    assert check['missing']==check['invalid']==check['unexpected_observations']==0
    assert check['comparison_rows']==raw(TEAMS/'daily_verifier/Crosscheck.json')['computed_calendar_matches']==2902
    assert check['first']=='2014-12-31' and check['last']=='2026-07-17' and check['last_full_month']=='2026-06'
    total=0
    for name,desc in [('Targets','target entries'),('Accounts','continuous accounts'),
                      ('Months','monthly records'),('Starts','overlapping annual scenarios')]:
        paired=agreed['files'][name]
        assert paired['independent']==baseline['files'][name+'.csv']['sha256']
        assert paired['primary']==signed['digests'][name+'.csv']
        rr=rows(MINE/'scored'/(name+'.csv'))
        count=len(rr)*len(rr[0])
        assert agreed['counts'][name]=={'fields':count,'records':len(rr)}
        assert f"{len(rr):,} {desc}" in md
        total+=count
    assert total==agreed['field_count']==411852 and 'within tolerance on all 411,852 checked fields' in md
    for k,v in agreed['maxima'].items():
        assert D(v)<=(D('1e-12') if k in ('drawdown','weight') else D('0.000001'))
    return total

def verify():
    assert sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12)
    assert sha(HERE/'FirstRead.txt')==OLD and sha(MAIN/'README.md')==PIN
    assert sha(MAIN/'report.py')==GEN
    md=read(MAIN/'README.md')
    assert runpy.run_path(str(MAIN/'report.py'))['report']()==md.encode('utf8')
    assert 'simulated $40,000 account' in md and 'December 29, 2026 UTC' in md
    links=re.findall(r'\[([^\]]+)\]\(([^)]+)\)',md)
    assert len(links)==27 and len(set(p for _,p in links))==25
    for title,path in links:
        assert title.strip() and sha((MAIN/path).resolve())
    for name,n in zip(['index_trend','ai_growth','sectors_us','world_rotation','multi_stability','defensive_companies'],
                      [226,227,228,229,230,235],strict=True):
        link='../teams/'+name+'/Tests.md'
        assert link in md and f'PIP-{n}' in read((MAIN/link).resolve())
    fields=receipts(md)
    acc={key(r):r for r in rows(MINE/'scored/Accounts.csv')}
    starts=rows(MINE/'scored/Starts.csv')
    cells=verify_tables(md,acc,starts)
    dates_and_accounts(md,acc,starts)
    extras=linked_accounts(md)
    sha(Path(__file__).resolve())
    result={'reviewed':PIN,'prior':OLD,'links':len(links),'table_values':cells,
            'allocation_labels':42,'compared_fields_in_agreement_receipt':fields,
            'fresh_scenarios':len(starts),'continuous_scenarios':len(acc),
            'source_checks':extras,'digests':files}
    text=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    output=HERE/'Receipt.json'
    if not output.exists():
        with output.open('xb') as f:f.write(text)
    assert output.read_bytes()==text
    print('Display OK',cells,'values',len(links),'links',hashlib.sha256(text).hexdigest())

if __name__=='__main__':
    if not __debug__:raise SystemExit('Do not disable assertions.')
    verify()
