"""A repeatable read-only export. Closed prefixes only. No live calls."""
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
import html,io,csv,gzip,zipfile,base64,sys,json
from summary_tick import *
from sale_level import from_observation
import timing as clock, attribution, observe_tick
DIR=Path(__file__).resolve().parent
WEB=DIR.parents[2]/'pip-marks/dashboard/web'
OUT=DIR.parents[3]/'outputs/Pip-Leap/Ticks'
FMT=DIR/'format_report.py'
PRIMARY=['capture-lock.json','analysis-lock.json','evidence-lock.json','timing-lock.json',
         'attribution-lock.json','timing-reference-lock.json']
EXPECTED=['34ffc6403a8a6903d66edf091cd3d9cc25b53a38e9296e8370787f157658e533',
'5db183895b09538889b94c4e2e0764230d1ee70574f01e873373af7ea1dcfd86',
'107a0d8424ff29cb3111953d608fa6d4c99b26a115127f81f15d298b6bb7defa',
'7e522319349b5ceaa15490449c1e9bd20b8d03f1307ca0c324697466290ff4dc',
'c9e5c891b70785a97fd39db50186e9b452b15cecbb067ebea684c27e7e2d19a8',
'3d74f1bd379c2193bf73c6ebf6a52cbafbfd6055e6ac488afc2053706ba7b3e8']
def preflight():
    check(confirm()==ANHASH)
    for j,f in enumerate(PRIMARY):
        p=DIR/f
        check(p.resolve()==p and digest(p.read_bytes())==EXPECTED[j],f)
        if j<2:continue
        table=local.uns(p.read_bytes())
        for name,h in (table['sources'] if j==2 else table).items():
            check(digest((DIR/name).read_bytes())==h,name)
    clock.check_lock()
def read(n):
    preflight()
    z,h=read_result(n)
    parts={}
    for f in ['Summary','Agreement','Intervals','Timing','Clock-agreement']:
        p=RESULTS/f'{f}-{n:02d}.json'
        check(p.resolve()==p)
        parts[f]=local.uns(p.read_bytes())
    s=parts['Summary'];a=parts['Agreement'];b=parts['Clock-agreement'];t=parts['Timing'];c=parts['Intervals']
    check(s['raw_sha256']==a['raw_sha256']==b['sample']==t['sample']==c['input']==h)
    check(not a['errors'] and a['tested']>0 and b['checks']>0)
    check(s['n']==a['slots']==b['n']==t['n']==c['n']==n)
    check(b['timing']==digest(J(t)) and b['code']==digest((DIR/'timing_check.py').read_bytes()))
    check(a['audit']==digest((DIR/'audit_tick.py').read_bytes()))
    check(c['code']==digest((DIR/'interval_check.py').read_bytes()))
    check(s['summary_hash']==digest((DIR/'summary_tick.py').read_bytes()))
    check(all(s[k]==v for k,v in aggregate(z).items()))
    return z,parts
def synthetic(empty=False):
    from test_ballot import one
    z=dict(n=36,rows=[],slots={},receipts={'tick-ready':35},source=[])
    t=dict(n=36,rows=[],candidates={},marks={})
    for i in range(36):
        k=str(i);t['candidates'][k]=None
        if i==4:
            z['slots'][k]=dict(status='missing');continue
        at=START+i*FREQ+2;count=0;pool=[]
        if not empty and i%7!=3:
            for j in range(4):
                r=one()
                ids=['ETH','BTC','SOL','ZEC']
                r.update(base=ids[j],symbol=ids[j]+'USDT',slot=i,decision=at,at=at-1)
                r['yes']=[12,11,10,9][j]
                r['mask']='1'*r['yes']+'0'*(12-r['yes'])
                r['passed']=r['yes']>=10
                if (j+i)%4:
                    r['later'].update(at=at+905,received=at+927)
                else:r['later']=None
                r['case']['in_book']=(i+j)%3
                z['rows'].append(r);count+=1
                if i%5==1 or j==2:
                    r.pop('case')
                    r.update(eligible=False,excluded='limits')
                else:
                    from ballot_tick import assess,Pattern
                    def p(mask):
                        y=mask.count('1');return Pattern(mask,y,y>=10,())
                    base=p(r['mask'])
                    dn=base if i%4==2 else p('1'*9+'000')
                    up=base if i%4==2 else p('1'*12)
                    down={1:dn,2:base if j==1 else dn}
                    for m in METHODS:r['case'][m]=assess(base,down,{1:up,2:up})
                if r['passed']:
                    pool.append({f:r[f] for f in ['symbol','at','team','base','quote','bid','ask','decision','slot','minimum','yes']}|dict(volume=70000-j))
        t['candidates'][k]=pool
        z['slots'][k]=dict(status='ready',received=at,counts=dict(selected=count))
        if pool:
            obs=[]
            if i%6:obs.append([at+86,at+81,99,98,99.8+i/24])
            if i%5:obs.append([at+940,at+926,100,100+i/30,102])
            t['marks'][k]=obs;t['rows'].append(clock.m.measure(pool[0],obs))
    t['results']=clock.m.report(t['rows'])
    return z,dict(Summary=aggregate(z),Timing=t,Intervals=dict(supported=dict(flags={})))

def page(z,parts,banner=''):
    d=parts['Summary'];timing=parts['Timing']
    interval=parts['Intervals']['supported'].get('flags',{}).get('additional',0)
    reasons={
        'extrema':'The last price is at or too close to an edge of the daily range.',
        'grid':'A displayed price is outside the expected grid.',
        'off_grid':'A displayed price does not fit the increment.',
        'no_grid':'No usable price increment.',
        'limits':'A proposed price is outside the permitted range.',
        'original_change':'The reported daily change disagrees with the prices.',
        'percent_precision':'The printed daily change could not be reproduced.',
        'vwap_precision':'The printed weighted price could not be reproduced.',
        'already_observed':'The original price was already present in an earlier packet with the same market timestamp.',
        'residual':'Volume totals cannot explain the last trade.',
        'quantity':'The last trade size cannot be separated from the reported total.'
    }
    items=[]
    for r in z['rows']:
        if score(r) not in ('flags','nines'):continue
        check(r['symbol'].isalnum() and r['symbol']==r['base']+r['quote'])
        items.append(r|dict(level=from_observation(r),states={m:status(r,m)for m in METHODS}))
    show=dict(d=d,items=items,interval=interval,explain=attribution.describe(timing),
              timing=timing,reasons=reasons,start=START)
    raw=J(show).decode('ascii').replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    layout=(DIR/'tick.html').read_text(encoding='utf8')
    layout=layout.replace('<section id="sources">',(DIR/'timing.html').read_text(encoding='utf8')+'<section id="sources">')
    layout=layout.replace('>Method</a>', '>Method</a>').replace('<a href="#sources">','<a href="#delay">Timing</a><a href="#sources">')
    files=[('Notes.md','Plain-language results'),('Flags.csv','Individual votes'),('Timing.csv','One lead per start'),
           ('Summary.json','All comparisons'),('Tick-kit.zip','Evidence and checks'),('SHA256SUMS.txt','File fingerprints')]
    links=''.join(f'<a class="file" href="{f}" download>{title}<small>{f.split(".")[-1].upper()}</small></a>' for f,title in files)
    style=(DIR.parent/'comparison/vote.css').read_text(encoding='utf8')+(DIR/'tick.css').read_text(encoding='utf8')
    style=style.replace('__FONT__',base64.b64encode((WEB/'manrope.woff2').read_bytes()).decode())
    info=('<div class="test">'+html.escape(banner)+'</div>') if banner else ''
    for k,v in [('BANNER',info),('FILES',links),('CSS',style),('JS',(DIR/'tick.js').read_text(encoding='utf8')),('INPUT',raw)]:
        check(layout.count('__'+k+'__')==1)
        layout=layout.replace('__'+k+'__',v)
    return layout.encode('utf8')

def stamp_iso(t):
    if t is None:return ''
    return datetime.fromtimestamp(t,tz=timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def csvraw(fields,rows):
    s=io.StringIO(newline='')
    writer=csv.DictWriter(s,fieldnames=fields,lineterminator='\n')
    writer.writeheader()
    for row in rows:
        for k,x in row.items():
            if isinstance(x,str):
                check(not x.lstrip().startswith(('=','-','@','+')) and not any(q in x for q in '\r\n\t'))
        writer.writerow(row)
    return s.getvalue().encode('utf-8-sig')

def ballot_rows(z):
    fields=['start','decision_utc','market_utc','base','quote','team','yes','flag','status','down_yes_min','down_yes_max',
            'up_yes_min','up_yes_max','price','tick','book_sides','eligibility_issue','last_only','with_daily',
            'ask','later_bid','later_market_utc','gross_pct','net_pct','minimum','flat_or_better','positive','margin_ticks','net_sign','example_cents','issue']+list(bpanel())
    out=[]
    for r in z['rows']:
        if score(r) not in ('flags','nines'):continue
        q=r.get('case',{});m=q.get('linked',{});v=r.get('later') or {}
        row={k:r[k] for k in ('base','quote','team','yes','price','ask','minimum')}
        row.update(start=r['slot']+1,decision_utc=stamp_iso(r['decision']),market_utc=stamp_iso(r['at']),
            flag='YES' if r['passed'] else 'NO',status=status(r),tick=q.get('step'),book_sides=q.get('in_book'),
            eligibility_issue=r.get('excluded',''),last_only=status(r,'last'),with_daily=status(r,'daily'),
            later_bid=v.get('bid'),later_market_utc=stamp_iso(v.get('at')),gross_pct=v.get('gross'),net_pct=v.get('net'))
        row.update({k:v for k,v in from_observation(r).items() if k!='example_label'})
        if m:
            for d in ('down','up'):
                row[d+'_yes_min']=min(m[d]);row[d+'_yes_max']=max(m[d])
        row.update({c:'YES' if f=='1' else 'NO' for c,f in zip(bpanel(),r['mask'])})
        out.append(row)
    return csvraw(fields,out)
def bpanel():
    import ballot_tick
    return ballot_tick.panel.AGENTS

def delay_rows(t,attrs):
    fields=['start','target_utc','status','number_of_flags','decision_utc','pair','team','yes','minimum','size',
            'original_market_utc','bid','ask','later_ask_market_utc','later_ask_receipt_utc','later_bid_at_ask','later_ask',
            'end_market_utc','end_receipt_utc','end_bid','span_original_seconds','span_delayed_seconds',
            'original_gross_pct','original_net_pct','delayed_gross_pct','delayed_net_pct',
            'difference_pp','midpoint_effect_pp','spread_effect_pp','later_disputes']
    by={r['slot']:r for r in t['rows']}
    rows=[]
    for i in range(t['n']):
        k=str(i);pool=t['candidates'][k]
        v=dict(start=i+1,target_utc=stamp_iso(START+FREQ*i),status='no_snapshot' if pool is None else 'no_flag',
               number_of_flags=len(pool) if pool is not None else None,decision_utc=stamp_iso(t.get('received',{}).get(k)))
        if i in by:
            r=by[i];d=r['delay'];p=r['sale'];x=attrs['attribution'].get(k,{})
            present=[bool(d['value']),bool(p['value'])]
            v.update(status='matched' if all(present) else 'missing_end' if present[0] else 'missing_later_ask' if present[1] else 'both_missing',
                pair=r['symbol'],team=r['team'],yes=r['yes'],minimum=r['minimum'],size=r['size'],
                decision_utc=stamp_iso(r['decision']),original_market_utc=stamp_iso(r['at']),bid=r['bid'],ask=r['ask'],
                later_ask_market_utc=stamp_iso(d['at']),later_ask_receipt_utc=stamp_iso(d['receipt']),later_bid_at_ask=x.get('later_bid'),
                later_ask=d['value'],end_market_utc=stamp_iso(p['at']),end_receipt_utc=stamp_iso(p['receipt']),end_bid=p['value'],
                span_original_seconds=r['original_span'],span_delayed_seconds=r['delayed_span'],
                difference_pp=r['difference'],midpoint_effect_pp=x.get('mid'),spread_effect_pp=x.get('spread'),
                later_disputes=sum(g['subsequent_dispute'] for g in (d,p)))
            if d['value'] is not None:
                at_mark=[z for z in t['marks'][k] if z[0]==d['receipt'] and z[1]==d['at']]
                check(len(at_mark)==1 and at_mark[0][-1]==d['value'])
                v['later_bid_at_ask']=at_mark[0][-2]
            for a in ('original','delayed'):
                for g in ('net','gross'):v[a+'_'+g+'_pct']=(r[a] or {}).get(g)
        rows.append(v)
    return csvraw(fields,rows)
def notes(d,t,attrs,c,checks,banner=''):
    p=d['cohorts']['flags']['linked'];w=d['price']['flags']['overall']
    timing=t['results']['all'];separate=d['cohorts']['nines']['linked']
    def val(n,s='%'):
        return f'{n:+.5f}'+s if n is not None else 'unavailable'
    def outcome(k):
        z=d['cohorts'][k]['linked']
        return f"{z['total']} | {z['resolved']} | {z['changed']} | {z['total']-z['resolved']}"
    def rate(n):return f'{n*100:.2f}%' if n is not None else 'unknown'
    def form(z):
        if z['n']==0:return 'unavailable'
        return f"{val(z['mean'])} from {z['n']} starts"
    return (f"""# Could a single tick change the decision?

{banner}

These are public research observations. No balance, swap or fill belongs to this report. The fixed test began at {stamp_iso(START)}. The last scheduled start in this file was {stamp_iso(START+(d['n']-1)*FREQ)}. Each start is twenty minutes after the last.

## The twelve votes

{len(d['observed'])} of {d['n']} scheduled starts supplied {d['rows']} pair observations. {d['complete']} had twelve complete checks, including {d['vetoed']} with a veto. {p['total']} cleared the threshold across {p['assets']} distinct assets and {p['times']} starts. Some assets can contribute repeatedly.

The main test moves the last trade by one permitted price increment down and up separately. It also updates daily change, turnover and weighted price. Each case counts at most once if either move changes the decision. All calculations keep other observations fixed. Conditions in the real market could change at the same time.

| Original result | Total | Resolved | Changed | Unknown |
|---|---:|---:|---:|---:|
| All passes | {outcome('flags')} |
| Exact tens | {outcome('yes10')} |
| Elevens | {outcome('yes11')} |
| Twelves | {outcome('yes12')} |
| Clear nines | {outcome('nines')} |

An original pass can lose approval. A nine without a veto can gain it. The linked test changed {rate(p['fraction'])} of resolved passes. Weighting each start with resolved passes equally gives {rate(p['equal_time'])}. Treating every uncertain or untestable pass as possibly stable or possibly changed gives a range from {rate(p['lower'])} to {rate(p['upper'])}. A further {c} cases become uncertain in the supplementary volume precision check. None of these fractions estimates the chance of a profitable order.

## Later bid

For original flags we have {w['paired']} later prices from {w['starts']} starts. {w['missing']} lack a mark. {w['gross_positive']} were above the starting ask before costs and {w['net_positive']} after the single 0.20% deduction. The mean giving each priced start equal weight is {val(w['gross'])} gross and {val(w['net'])} after the deduction. Only the exact original team and quote currency can supply the later bid. The market timestamp must be 900 to 1,080 seconds after receipt.

Of the {w['count']} flags, the stated pair minimum was above the illustrative $0.82 ticket in {w['above']} cases, within it in {w['within']} and unknown in {w['no_minimum']}. Quote currency is assumed to be at parity. This comparison cannot establish account access, order rounding, fill size, realized fees or a trade path to the wallet. The public panel does not send orders.

## Reading the sale targets

The supplemental Flags.csv columns take the exact decimal representations of the parsed prices. With a verified tick, flat_or_better is the first grid step at which 0.998 times the later bid equals or exceeds the original ask. The positive column requires strictly more. margin_ticks counts steps relative to flat_or_better. Gaps in the tick or a display price outside that grid prevent a tick distance. example_cents is the hypothetical change in cents for $0.82 at quote parity, even if that amount cannot be ordered. No conversion, lot rounding, price limits, actual delivery or priority fee is modeled.

## Separate timing comparison

Rank the original flags by votes, turnover and ascending symbol. Each start can supply one pick. We selected {timing['picks']} and obtained both follow-up prices for {timing['matched']}. The matched set includes {timing['paired_coins']} different assets. We looked for a later ask 60–150 seconds from receipt and one common bid at 900–990 seconds. The original ask may already have been up to 120 seconds old. Prices need to come from the same symbol and category. The later ask shortens the measured exposure.

- The original ask gives {form(timing['first'])} on the matched set and {form(timing['all_original'])} with every usable end price.
- Under the later ask the matched result is {form(timing['later'])}.
- The mean of the matched differences is {val(timing['difference']['mean'],' percentage points')}. The median is {val(timing['median'],' percentage points')}. With equal asset weights the mean difference is {val(attrs['equal_asset_mean'],' percentage points')}.
- Missing prices leave a possible {timing['delayed_limits'][0]}–{timing['delayed_limits'][1]} delayed positive outcomes among all picks. There were {timing['disputes']} later timestamp or price disputes in either window. A later observation never replaces the first qualified read.

The midpoint and spread terms in Timing.csv add to the difference before display rounding. They cannot identify why a price moved. Summary.json includes both halves and omissions of individual assets. The timing comparison shares observations with the tick comparison. It is a diagnostic on the same sample.

## Files

- Tick.html opens offline. Flags.csv contains all passes and veto-clear nines with each original vote. Timing.csv includes starts with no pick. CSV start numbers are one-based, while JSON indexes start at zero. Times are UTC. Prices and minimums use the named quote. Net returns are in percent and differences in percentage points.
- The evidence kit contains normalized public decisions, timing receipts for selected pairs, methodology, file hashes and an offline arithmetic check. Coverage extends to the submitted observations only. Provider packets are represented by hashes. The reader can recalculate from the saved decisions. These checks do not authenticate the time of collection or independently verify a provider.
- {checks}

See the official [market data endpoint](https://developers.binance.com/en/docs/products/spot/faqs/market_data_only) and [price and order filters](https://github.com/binance/binance-spot-api-docs/blob/master/filters.md). A positive illustration cannot establish repeatable returns.
""").encode('utf8')

def hashed(objects):
    return ''.join(f'{digest(b)}  {label}\n' for label,b in sorted(objects.items())).encode('utf8')

def archive(objects):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:
        for f,x in sorted(objects.items()):
            check(Path(f).name==f)
            m=zipfile.ZipInfo(f,date_time=(2026,12,27,0,0,0));m.external_attr=0o644<<16
            z.writestr(m,x,compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
    return stream.getvalue()

def build(z,p,banner=''):
    d=p['Summary'];t=p['Timing'];e=p['Intervals'];ex=attribution.describe(t)
    addition=e['supported'].get('flags',{}).get('additional',0)
    annot=('The independent ballot check compared %d fields. The reference timing check compared %d. Both agreed under their stated conventions.' %
        (p['Agreement']['tested'],p['Clock-agreement']['checks'])) if 'Agreement' in p else 'Synthetic display checks only.'
    text=notes(d,t,ex,addition,annot,banner)
    result=dict(summary=d,timing=t['results'],attribution=ex,interval=e,ballot_review=p.get('Agreement',{}),
                timing_review=p.get('Clock-agreement',{}),label=banner or 'Complete public sample')
    files={'Flags.csv':ballot_rows(z),'Timing.csv':delay_rows(t,ex),'Notes.md':text,
           'Tick.html':page(z,p,banner),'Summary.json':J(result),'manrope-LICENSE.txt':(WEB/'manrope-LICENSE.txt').read_bytes()}
    proof={x:(DIR/x).read_bytes() for x in PRIMARY+['Timing.md','Method.md','Attribution.md','Rounding.md',
        'timing_math.py','attribution.py','verify_report.py','sale_level.py','test_sale_level.py']}
    proof.update({'Notes.md':text,'Summary.json':files['Summary.json'],'Flags.csv':files['Flags.csv'],
        'Timing.csv':files['Timing.csv'],'Ballots.json':J(z),'Clocks.json':J(t),
        'Instructions.txt':('Extract to one directory. Run python -B verify_report.py in that directory using Python 3.11 or newer. '
                            'No package installation, credentials or network calls are needed. Read Notes.md first. '
                            'The historical lock files identify the original source tree. The normalized records and kit '
                            'are independently covered by the checksums here. Synthetic tests may use invented clock values.\n').encode()})
    proof['SHA256SUMS.txt']=hashed(proof)
    files['Tick-kit.zip']=archive(proof)
    files['SHA256SUMS.txt']=hashed(files)
    return files

def output(target,files,verify=False):
    check(target==target.resolve() and not target.is_symlink())
    if not verify:target.mkdir(exist_ok=True)
    check(target.is_dir())
    for file,b in files.items():
        p=target/file;check(p.resolve()==p and p.parent==target)
        if not verify:retain(p,b)
        check(p.read_bytes()==b)
    check({p.name for p in target.iterdir()}==set(files))
    print(target.name,len(files),digest(files['Tick.html']),digest(files['Tick-kit.zip']),len(files['Tick-kit.zip']))

def main(kind,action):
    check(action in ('publish','preview','verify'))
    demo=kind in ['mixed','empty']
    if action!='preview':check(kind=='36')
    z,parts=synthetic(kind=='empty') if demo else read(int(kind))
    banner=('Synthetic interface test · Invented values only' if demo else
        'Interim measurements · '+kind+' of 36 scheduled starts' if int(kind)<36 else '')
    dest=DIR/('edition-'+kind) if action=='preview' else OUT
    output(dest,build(z,parts,banner),action=='verify')
if __name__=='__main__':
    main(*sys.argv[1:])
