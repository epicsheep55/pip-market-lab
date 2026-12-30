"""Build the local entry report from independently checked files."""
from replicate import *
import io,csv,html
from datetime import datetime
PR=HERE.parent/'priority'
WEB=STAGE/'dashboard/web'
TARGET=HERE.parents[3]/'outputs/Pip-Leap/Access'
PREVIEW=HERE/'stage'
SLOTS='fcb17b7af1e3843030a35479a6b337050c9c8aec3e38ff989e246b61e5a7f77f'
STRESS='c390e8aa9bd59f2f9d82bdfd2d6cbc61d05159c468413f3ca9767d52a9f0ff91'
BASE='f46c302b215090a7cafce44007f554f0d5daa19ad441f9b800e95d38f73db2be'
BUILD='8dc8563a5f4b253862041a22d48a0d6d9c4ee59aa196842b8e8216c74bfe868f'
def fixed(p,proof):
    raw=prior(p);check(sha(raw)==proof,'study revision')
    return strict(raw)
def current():
    scores=fixed(PR/'slots.json',SLOTS);s=fixed(PR/'stress.json',STRESS)['counters']
    tests=strict(prior(PR/('suite-'+BUILD[:16]+'.json')))
    check(tests['build']==BUILD and tests['passed']==2168 and tests['base']==BASE)
    check([s[k]for k in ['cases','higher','more_distinct_venues','less_distinct_venues']]==[8064,1320,78,305])
    data=compare();check(external_check(data)==124)
    check(data['early']==486376444 and data['late']==486376449)
    groups=scores['points']
    check([groups[0][k]for k in ['rows','markets','cleared','preconditions','votes','approvals','entry_flags']]==[4604,153,74,24,9,7,0])
    check(groups[1]['rows']==groups[1]['blocked_by_both']==935)
    check(groups[2]['rows']==516 and groups[2]['best']==4 and scores['min_consecutive']==322)
    first=scores['options']['cut2_5'];check(first['full_batches']==1534 and first['partial_batches']==1)
    high=[]
    for row in scores['high']:
        check(row['label']in ['SOLC','TAPP','Freenet','JOB'])
        check(row['clear']and row['yes']in (10,11))
        issues=tuple(row['required'])
        check(row['approved']==(not issues))
        answer={('DEV_WATCHER',):'Holder stability blocked',('SNIPER_EXEC',):'Entry chart blocked',():'Passed the vote'}[issues]
        high.append(dict(when=row['when'],label=row['label'],yes=row['yes'],answer=answer,entry_recorded=False))
    check(len(high)==9 and len({t['label']for t in high})==4)
    pools=[]
    for r in data['records']:
        if r['matched']:
            check(all(r['record'][k] is True for k in ['swaps','open_time_met','positive_balances','active_indicator']))
        u=r.get('supplement',{})
        if u:
            check(u['distribution']is False and u['lock']is not True)
            check(u['contract_checks']==(not r['label'].startswith('RAY-')))
        pools.append(dict(pair=r['label'],type=dict(classic='AMM v4',standard='CPMM',concentrated='CLMM')[r['kind']],
            tvl=r['tvl'],matched=r['matched'],market=r['public_id'],slots=r['pool_size'],
            one=u.get('largest'),ten=u.get('top10'),lock=u.get('locked'),reported_at=u.get('at'),
            control=not bool(u),matched_report=u.get('matched'),provider_check=u.get('contract_checks')))
    real=[v for v in pools if not v['control']]
    check(len(real)==16 and sum(v['matched']for v in real)==15)
    check(sum(v['lock']is None for v in real)==8)
    check(sum(v['tvl']>=25000 for v in real)==6)
    counts={k:{x:y for x,y in v.items()if x in ['one_per_batch','repeat_rows','full_batches','unique']}for k,v in scores['options'].items()}
    return dict(pools=pools,high=high,counts=counts,groups=groups,stress=s,tests=tests,
        sample=dict(first=scores['start'],last=scores['end'],excluded=383,repeat=scores['min_consecutive']),
        public=dict(inventory_rows=data['count'],slot=data['late'],timestamp=data['clock'],checked=data['limits']),
        guardrails='Receipts are absent. No purchase, authorization or wallet change is indicated by this report.',
        provenance=dict(method=DOC,listings=INDEX,bank=SEAL,risk=INDEX_RISK,historical=SLOTS,source=scores['source'],synthetic=STRESS))
def table(records):
    b=io.StringIO(newline='')
    output=csv.DictWriter(b,fieldnames=records[0].keys(),lineterminator='\n')
    output.writeheader()
    for r in records:
        check(all(not isinstance(q,str) or not q.startswith(('=', '-', '+','@','\t','\r')) for q in r.values()))
        output.writerow(r)
    return b.getvalue().encode('utf-8-sig')
def files():
    d=current()
    def txt(n):return prior(HERE/n).decode()
    css=prior(HERE.parent/'weekly/reader.css').decode()
    css=(css+'\n'+txt('page.css')).replace('__FONT__',base64.b64encode(prior(WEB/'manrope.woff2')).decode())
    page=txt('page.html').replace('__STYLE__',css).replace('__SCRIPT__',txt('page.js')).replace('__DATA__',pack(d).decode().replace('<','\\u003c'))
    check('https:' not in page and 'http:'not in page and 'fetch('not in page)
    head=page[:page.index('<body>')].replace('Pip · Entry checks','Pip · Method and sources')
    notes=head+'<body><main class="wrap" style="padding:34px 0">'+txt('notes.html')+'</main></body></html>'
    contents={'Access.html':page.encode(),'Notes.html':notes.encode(),'Pools.csv':table(d['pools']),'HighVotes.csv':table(d['high']),
              'Outcomes.json':pack(d),'manrope-LICENSE.txt':prior(WEB/'manrope-LICENSE.txt')}
    contents['SHA256SUMS.txt']=''.join(f'{sha(v)}  {k}\n'for k,v in sorted(contents.items())).encode()
    return contents
def verify(directory,b):
    check(directory.resolve()==directory and {v.name for v in directory.iterdir()}==set(b))
    for name,v in b.items():check(v==prior(directory/name),name)
    print(directory.name,sha(b['Access.html']),len(b),'files')
if __name__=='__main__':
    b=files()
    if sys.argv[1:]==['preview']:
        check(PREVIEW.resolve()==PREVIEW)
        PREVIEW.mkdir(exist_ok=True)
        for n,v in b.items():
            q=PREVIEW/n;check(q.resolve()==q);q.write_bytes(v)
        verify(PREVIEW,b)
    elif sys.argv[1:]==['publish']:
        verify(PREVIEW,b)
        check(TARGET.resolve()==TARGET)
        TARGET.mkdir(exist_ok=True)
        for n,v in b.items():
            q=TARGET/n
            if not q.exists():put(q,v)
        verify(TARGET,b)
    elif sys.argv[1:]==['verify']:verify(TARGET,b)
    else:raise SystemExit(1)
