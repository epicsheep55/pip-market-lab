"""One offline view. Extend the checked comparison without rebuilding its original data."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import *
PAGE_NEW='Growth.html'
SCORE='6ec1992e9c9d92362dee09b94338313d1de6f556a304601a500871ad42571fd0'
TRACE='7b58e4af303f5bf64205b28d4df39565936c8181457d937f00e85fd06ccbca3c'
AUDIT='ebb7c1a289e6aeb7a09164499c05b3b6bab4efc974eda815466430b4f4517d4c'
PRIOR_PAGE='e81aaa750f8d0670e886b3e7759f5b7d24fe036a2be785668fdb29db66c98272'
LINKS={**DOCS,'full':'continuation/README.md','missing':'continuation/No-coin.md',
    'modelcost':'costs/round16/Review.md','windows':'robustness/round17/Review.md','timecheck':'timing/README.md',
    'hold':'ideas/round15/Review.md','monthcheck':'ideas/round17/Review.md','mix':'robustness/round17/Bounds.md',
    'catalog':'preflight/Catalog.md','check':'preflight/README.md','match':'evidence/round18/Review.md'}
def once(source,before,after):
    assert source.count(before)==1,before
    return source.replace(before,after)
def verify_inputs():
    assert sha(read('proof/Inputs.json'))==TRACE
    log=obj('proof/Inputs.json')
    assert log['script']==sha(read('proof/inputs.py')) and sha(read('proof/Evidence.json'))==log['output']==SCORE
    for k,h in log['files'].items():assert sha(read(k))==h,k
    d=obj('proof/Evidence.json')
    assert sha(read('evidence/round18/Summary.csv'))==AUDIT
    seen=set()
    for r in records('evidence/round18/Summary.csv'):
        name,p,m=key=r['method'],r['period'],r['micro']
        assert key not in seen
        seen.add(key)
        x=d['details'][name][p][m]
        sums=d['methods'][name][p]['settings'][m]
        assert D(sums['cash'])==D(r['cash']) and sums['trades']==int(r['sales'])
        z=x['monthly']
        assert z['bestMonth']==r['best_month']
        for a,b in zip('count wins total bestNet excluding'.split(),'complete positive_months complete_net best_net cash_no_month'.split(),strict=True):
            assert D(z[a])==D(r[b]),(a,b,r)
        w=x['hundred']
        if w['count']:
            assert int(r['windows'])==w['count']
            assert [v['positive']for v in w['outcomes']]==[int(r[k])for k in ('windows_positive','windows_no_best','windows_no_asset')]
        else:assert w['outcomes']is None and all(r[k]=='' for k in r if k.startswith('windows'))
    assert len(seen)==54
    return d
def build_page(dir,d):
    prior=DEST/'Results.html'
    assert sha(prior.read_bytes())==PRIOR_PAGE
    links={k:relative(P/name,dir) for k,name in LINKS.items()}
    for src in LINKS.values():read(src)
    links['archive']=relative(DEST/'Breakdown.html',dir)
    assert sha((DEST/'Breakdown.html').read_bytes())==ORIGINAL
    links['prior']=relative(prior,dir)
    text=lambda n:read(n).decode('utf-8')
    page=text('current/view.html')
    js=text('current/go.js')
    css=text('current/screen.css')+'\n'+text('proof/repeat.css')
    page=once(page,'Combining nine methods earned money in both full histories. Both gains depended on ZEC. The same rule lost money on the recent restart.',
              'Holding winners longer helped in both histories. The later gain depended on ZEC. Starting again in August left $7.85.')
    page=once(page,'<button data-view="compare"','<button data-view="repeat" aria-pressed="false">Repeat tests</button>\n<button data-view="compare"')
    page=once(page,'Compare <i>8</i>','Compare <i>9</i>')
    page=once(page,'Team work <i>50</i>','Teams <i>50</i>')
    page=once(page,'<section id="compare" hidden>',text('proof/repeat.html')+'\n<section id="compare" hidden>')
    page=once(page,'Eight methods on three starts','Nine methods on three starts')
    page=once(page,'The original, weekly and six-hour rules anchor the comparison. The other five test different choices on the same history.',
        'Longer hold uses the combined vote and changes when to sell. All nine use the same price histories. Each balance starts at $8.')
    page=once(page,'fixed shares of the 30 recorded results','fixed shares of the 31 recorded results')
    page=once(page,'<h2 class="teamtitle">','''<div class="effort"><div class="line topline"><h3>One team maintains the plan</h3><a data-doc="catalog">See the overlap check</a></div>
<p>Evidence breaks down the goal. The other four leads assign a distinct task when its inputs are ready. A shared record prevents each team from collecting the same data.</p>
<p>In the replacement study, 4,130 sales used 1,123 distinct lots. The other 3,007 were repeat uses. Verification of the numbers did not add new trades.</p></div>
<h2 class="teamtitle">''')
    page=once(page,'One reviewer covers the differences.','A single reviewer covered the differences.')
    page=once(page,'<a data-doc="match">Verification</a>','<a data-doc="match">Verification</a><a data-doc="prior">Previous release</a>')
    page=once(page,'The four checklist items','The four original checklist items')
    page=once(page,'No bar estimates the odds of profit.','No bar estimates the odds of profit. The checklist measures answered questions. An open price check prevents verification even if all historical tests look good.')
    page=once(page,'Complete months only. Costs include','The winning count uses full months only. Costs include')
    js=once(js,"const variants=['plurality',","const variants=['continuation','plurality',")
    js=once(js,"let name='plurality',","let name='continuation',")
    js=once(js,"'Checks passed'","'Original tests passed'")
    js=once(js,'stress();comparison()','stress();comparison();showRepeat()')
    js=once(js,'teamWork();refresh()',text('proof/repeat.js')+'\nrepeatSetup();teamWork();refresh()')
    body=json.dumps(dict(d,links=links),separators=(',',':'),ensure_ascii=False).replace('<','\\u003c')
    page=page.replace('@@CSS@@',css).replace('@@DATA@@',body).replace('@@JS@@',js)
    assert '@@'not in page and page.count('<script')==2 and "connect-src 'none'" in page
    assert not re.search(r'(?i)(?:https?://|file:/|[a-z]:\\|XMLHttpRequest|fetch\s*\()',page)
    return page.encode()
def publish(mode,*h):
    assert mode in ('preview','release','verify')
    d=verify_inputs()
    preview,final=[build_page(dir,d)for dir in (BOX,DEST)]
    proof=pack(dict(program=sha(read('proof/release.py')),draft=sha(preview),published=sha(final),sources=traces,base=PRIOR_PAGE))
    hashes=[sha(preview),sha(final),sha(proof)]
    if mode!='preview':assert list(h)==hashes
    save_doc(BOX/('Draft-'+hashes[0][:12]+'.html'),preview,mode=='preview')
    save_doc(BOX/('Record-'+hashes[2][:12]+'.json'),proof,mode=='preview')
    if mode!='preview':save_doc(DEST/PAGE_NEW,final,mode=='release')
    print(*hashes)
    print(len(traces),'inputs',len(final),'bytes')
if __name__=='__main__':publish(*sys.argv[1:])
