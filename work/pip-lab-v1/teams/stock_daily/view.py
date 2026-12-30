"""PIP-233 offline renderer. Only derived changes and account aggregates are embedded."""
import argparse,base64,datetime,hashlib,html,json,math,re,sys
from decimal import Decimal
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
WEB=LAB/'combined_scan/rev2/scratch/dashboard/web'
sys.path.insert(0,str(HERE))
from source import check, SECTORS, DIGEST
EXPECTED_SEAL='a069daa8a48d0f57b02bdb824efc7340fb7680211daa067b28c4191d9a6e49d3'
NAMES={
    'index':{'SPY':'S&P 500 fund','QQQ':'Nasdaq 100 fund','IWM':'Russell 2000 fund',
             'EFA':'Developed markets','EEM':'Emerging markets','DIA':'Dow 30 fund','VTI':'Total US market','VOO':'S&P 500 fund'},
    'company':{'GOOG':'Alphabet C','GOOGL':'Alphabet A','NVDA':'NVIDIA','COST':'Costco','XOM':'Exxon Mobil',
               'KO':'Coca-Cola','WMT':'Walmart','JNJ':'Johnson & Johnson','JPM':'JPMorgan Chase',
               'AAPL':'Apple','TSLA':'Tesla','META':'Meta Platforms','AMZN':'Amazon','MSFT':'Microsoft',
               'AVGO':'Broadcom','AMD':'Advanced Micro Devices','NFLX':'Netflix','PEP':'PepsiCo',
               'CVX':'Chevron','V':'Visa','BRK-B':'Berkshire Hathaway B','UNH':'UnitedHealth'},
    'sector':{'XLB':'Materials','XLE':'Energy','XLF':'Financials','XLI':'Industrials','XLK':'Technology',
              'XLP':'Consumer staples','XLU':'Utilities','XLV':'Health care','XLY':'Consumer discretionary'},
    'other':{'IEF':'7–10 year US Treasuries','GLD':'Gold','LQD':'Investment grade bonds','HYG':'High yield bonds',
             'TLT':'Long US Treasuries','SHY':'Short US Treasuries','VNQ':'Real estate','TIP':'Inflation linked bonds',
             'UUP':'US dollar','DBC':'Commodities'}
}
FILES=['Scan.json','Study.json','DailyRisk.json']
def enc(x):
    return (json.dumps(x,sort_keys=True,indent=2,allow_nan=False,ensure_ascii=True)+'\n').encode('ascii')
def base(b):
    return base64.b64encode(b).decode('ascii')
def pin(b):
    return hashlib.sha256(b).hexdigest()
def out(f,b):
    check(f.resolve()==f and f.is_relative_to(HERE),'Unsafe file location')
    if not f.exists():
        with f.open('xb') as p:p.write(b)
    check(f.read_bytes()==b,'Existing file differs')
    return pin(b)
def example():
    from test_daily import DATES,raw,read,scan,score
    from daily_risk import report
    tickers=sorted(set(SECTORS)|set('EFA EEM GLD IEF JPM SPY QQQ IWM NVDA GOOGL COST XOM KO WMT JNJ'.split()))
    def simulated(i,k):
        x=tickers.index(k)
        return round(100+.014*i+.006*x*i+45*math.sin(i/(70+x)+x)+7*math.cos(i/15+x),4)
    a=read(raw(tickers=tickers,v=simulated))
    s=scan(a)
    t=score(a)
    r=report(a,t)
    where=HERE/'mock'
    where.mkdir(exist_ok=True)
    receipt={'digest_type':'invented','digests':{}}
    for file,doc in zip(FILES,(s,t,r)):
        receipt['digests'][file]=out(where/file,enc(doc))
    return out(where/'Results.json',enc(receipt))
def group(ticker):
    return next((k for k,x in NAMES.items() if ticker in x),'other')
def compact(s,t,r):
    for key in ('as_of','through_as_of_lf_sha256','source_sha256','first_session','session_count'):
        check(s[key]==t[key]==r[key],'Data sources differ')
    check(s['kind']=='scan' and t['kind']=='test','Incorrect study')
    stocks=[]
    for x in s['instruments']:
        k=x['ticker']
        g=group(k)
        check(re.fullmatch(r'[A-Z][A-Z0-9.-]{0,17}',k),'Ticker')
        stocks.append({'symbol':k,'tag':g,'name':NAMES[g].get(k,'Other listing'),
                       'above':x['above_sma_200'],'draw':x['drawdown_252_pct'],
                       'mom':[x[f'return_{i}_pct'] for i in (21,63,252)]})
    check(len(stocks)==len(set(f['symbol'] for f in stocks)) and any(f['symbol']=='SPY' for f in stocks),
          'Missing or overlapping funds')
    cases={}
    losses={(x['cost'],x['strategy']):x['with_entry']['max_pct'] for x in r['paths']}
    for fee in ('low','standard','stress'):
        cases[fee]={}
        for name,record in t['summaries'][fee].items():
            d=record['all']
            cases[fee][name]={'end':d['ending_value'],'avg':d['monthly_average'],
                'target':d['months_at_goal'],'sales':d['sales'],'loss':losses[fee,name],
                'bad':d['losing_months'],'year':(record['first_year'] or {}).get('net'),
                'next':(record['following'] or {}).get('monthly_average'),
                'years':record['rolling_years'],'hits':record['rolling_years_at_goal']}
    dates=t['decisions']
    return {'securities':stocks,'date':s['as_of'],'sessions':s['session_count'],
            'start':s['first_session'],'months':len(dates),
            'range':[dates[0]['period'],dates[-1]['period']] if dates else [],
            'pending':bool(t['coverage']['incomplete']),'market':s['market'],
            'assess':t['assessment']['simulation_check'],'cases':cases}
def build(mock,receipt):
    where=HERE/('mock' if mock else 'primary')
    check(DIGEST.fullmatch(receipt),'Provide the release digest')
    records={}
    def take(f):
        check(f.resolve()==f and f.is_file() and f.is_relative_to(LAB),'Local file required')
        b=f.read_bytes()
        k=f.relative_to(LAB).as_posix()
        check(records.setdefault(k,pin(b))==pin(b),'File drift')
        return b
    def src(name):
        return take(HERE/name).decode('utf8').replace('\r\n','\n')
    take(HERE/'view.py')
    b=take(where/'Results.json')
    check(pin(b)==receipt,'Receipt changed')
    summary=json.loads(b)
    check(mock == (summary.get('digest_type')=='invented'),'Wrong source')
    if not mock:
        check(summary['seal']==EXPECTED_SEAL and pin(take(HERE/'Seal.json'))==EXPECTED_SEAL,'Method changed')
    docs=[]
    for name in FILES:
        b=take(where/name)
        check(pin(b)==summary['digests'][name],'Source drift')
        docs.append(json.loads(b))
    data=compact(*docs)
    data['example']=mock
    # The explanation belongs only to this checked history, never the fictional fixture.
    explanation=''
    if not mock and summary['digests']['Study.json']=='1e0de013519b4895cbf25cb956d6030f95ca2f8599dc671a32a53810027784a5':
        why=take(HERE/'Attribution.json')
        check(pin(why)=='161e69e4c91d1d3f24e1a0a4da74988274b04c18e6c1641bf2905cda156c4012','Attribution changed')
        a=json.loads(why)
        check(a['study']==summary['digests']['Study.json'],'Different monthly exposure')
        diff=a['comparisons']['trend_breadth']
        n=diff['count']
        gain=Decimal(diff['pct'])
        check(gain>0 and all(x['breadth']['sales']<100 for x in data['cases'].values()),'Different outcome')
        explanation=(
            '<p id="why" class="note"><strong>Why the sector check lagged</strong></p>'
            f'<p>The sector check kept the account in cash for {n} months when trend alone held SPY. '
            f'SPY rose in {diff["positive"]} of those months and gained {gain:.2f}% across all {n} combined before costs. '
            'The rule also fell short of the research minimum of 100 completed sales.</p>')
    payload=json.dumps(data,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    day=datetime.date.fromisoformat(data['date'])
    js="\n'use strict';\nconst evidence="+payload+";\n"+src('market.js')+'\n'
    check('</script' not in js.lower(),'Unsafe markup')
    tags={'JS':js,'HASH':base(hashlib.sha256(js.encode()).digest()),'STYLE':src('market.css'),'EXPLAIN':explanation,
          'FONT':base(take(WEB/'manrope.woff2')),'LICENSE':html.escape(take(WEB/'manrope-LICENSE.txt').decode()),
          'ASOF':data['date'],'DATE':f'{day.day} {day.strftime("%B %Y")}',
          'LABEL':'Illustration only · Invented prices' if mock else 'Historical close · US market',
          'TITLE':'Fixture · ' if mock else ''}
    text=src('market.src')
    for key,value in tags.items():
        text=text.replace('@@'+key+'@@',value)
    check(not re.search(r'@@[A-Z]+@@',text),'Incomplete document')
    blob=text.encode('utf8')
    return blob,enc({'method':'PIP-233','mock':mock,'sha256':pin(blob),'inputs':records})

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('task',choices=['mock','preview','release','check'])
    parser.add_argument('receipt',nargs='?')
    parser.add_argument('page',nargs='?')
    args=parser.parse_args()
    mock=args.task=='mock'
    receipt=example() if mock else args.receipt
    html_data,record=build(mock,receipt)
    sha=pin(html_data)
    suffix=sha[:12]
    draft=HERE/f'Preview-{suffix}.html'
    sources=HERE/f'Preview-{suffix}.json'
    final=HERE/'Market.html'
    if args.task in ('preview','mock'):
        out(draft,html_data)
        out(sources,record)
        print(draft.name,sha,receipt)
    else:
        check(not mock and args.page==sha and draft.read_bytes()==html_data and sources.read_bytes()==record,
              'Reviewed preview required')
        if args.task=='release':
            check(not final.exists(),'Already published')
            out(final,html_data)
        check(final.is_file() and final.read_bytes()==html_data,'Publication drift')
        print('Market.html',sha,receipt)
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
          'Use Python 3.12 -B -I -S')
    main()
