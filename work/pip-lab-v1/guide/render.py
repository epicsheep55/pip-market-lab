"""Make the dated local research guide from earlier checked artifacts."""
from pathlib import Path
from hashlib import sha256
from decimal import Decimal
import sys,os,base64,json,re
G=Path(__file__).resolve().parent
LAB=G.parent
ROOT=LAB.parents[1]
DAY=ROOT/'outputs/Pip-Day'
E=10**11
CHARGES='84e53f5fce2e403e04cbfb4eba409fc0ce332f5b712466845cc0314ffbcfac24'
PINS={
  "cost_attribution/Match.json": "efe90e58ccda467eb3f24af3c5df9106616754fde58f85ff252516fc81b3f978",
  "teams/step_down/Results.json": "5b5fa11763f73bd82c678771039024ca3adf76f0538ad1434fba72b5df5b4da5",
  "teams/step_down_review/Match.json": "00c032454873d5d87d648f20904a0385e02b4862b85101e8a15889035cb7fc94",
  "teams/step_down_review/Supplement.json": "0e4e2441a4a2a6bf03f4da39fbe06b42d962e29c2d05a7bb3f45ae27d4b9fd95",
  "cost_attribution/README.md": "294411c05c0b05b59d4919e5b3ca890958d59230baac66991449fad42a437767",
  "first_entry/README.md": "b199e18109985fa9a927796847380e085504ef4be9daf6fd63956665c61e1c71",
  "teams/setup_once/README.md": "1c3d624fa16591eaf086d4faaede22650379349161e2be49153ff9bdb99e1965",
  "teams/step_down/README.md": "6dbe73d64ac1c8307c4fe66c0a5f5f3364dafe4c50a75f45e4451c8c4e98a95f",
  "../../outputs/Pip-Checks/Checkpoint.html": "a6b13dd78d893679c02d82a94ca2d0653c87ab0ad7175cf1045ed6fe78b45fc1",
  "../../outputs/Pip-Day/Strategies.html": "a02c296a0098e3e54262fb4abfd9a9a33fef67214fa91ed97c37d3c5a6e8c728",
  "../../outputs/Pip-Day/Discovery.html": "9ef5a6b445dad01ef9c4c22aa64e07d5f3e33d6aa9fffce33ae18a10b99069bd"
}
FONT='8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e'
LICENSE='638bcd49dc65d44e9b7c427147ace7929dce7f1b51ea36c841c00c1fd500df21'
SOURCES={'ACCOUNTING':'cost_attribution/README.md','FALLBACK':'teams/step_down/README.md','ENTRY':'first_entry/README.md','SETUP':'teams/setup_once/README.md'}
URLS={k:'../../work/pip-lab-v1/'+v for k,v in SOURCES.items()}
PAGES={'Morning':('Morning.html','First edition','Discovery.html','Checkpoint.html',None),
       'Afternoon':('Afternoon.html','Second edition','FirstApprovals.html','Decisions.html','First.html'),
       'Guide':('Guide.html','Day review','Approvals.html','Start.html','Start.html')}
def check(test,msg='guide integrity'):
    if not test:raise ValueError(msg)
def digest(b):return sha256(b).hexdigest()
def exact(p,h=None):
    check(p.resolve()==p and p.is_relative_to(ROOT) and p.is_file() and 0<p.stat().st_size<30000000,p.name)
    b=p.read_bytes()
    if h is not None:check(digest(b)==h,p.name)
    return b
def output(p,b):
    check(p.resolve()==p and (p.parent==DAY or p.is_relative_to(G))and p.parent.is_dir())
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(exact(p)==b,p.name)
def saved(n):
    return json.loads(exact(LAB/n,PINS[n]))
def pack(d):return (json.dumps(d,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
def history():
    m=saved('cost_attribution/Match.json')
    a=json.loads(exact(LAB/'cost_attribution/Charges.json',CHARGES))
    u=saved('teams/step_down/Results.json')
    v=saved('teams/step_down_review/Match.json')
    z=saved('teams/step_down_review/Supplement.json')
    check(m['sources']['operator']==CHARGES and m['matched']==432)
    check(v['lead']==PINS['teams/step_down/Results.json'] and z and u['initial']==8*E and u['scale']==a['scale']==E)
    result={}
    for rule in ('recovery','continuation'):
        prefix='continuous/standard/'+rule
        s=a['paths'][prefix]['all']
        x=u['accounts'][prefix+'/fixed']
        y=u['accounts'][prefix+'/fallback']
        for path in (x,y):
            check(path['status']=='resolved' and path['sold']==path['bought']==len(path['trades']))
            check(path['cash']==path['closing']==8*E+sum(t['net'] for t in path['trades']))
        check(x['sold']==s['sold'] and x['net']==s['net']==s['price']-s['conversion']-s['network']-s['locked'])
        check(y['sold']>x['sold'] and 0<y['closing']<x['closing']<8*E and s['price']<0)
        result[rule]=dict(closing=x['closing'],sold=x['sold'],price=s['price'],conversion=-s['conversion'],
            network=-s['network'],locked=-s['locked'],net=s['net'],fallback_closing=y['closing'],fallback_sold=y['sold'],
            delta_closing=y['closing']-x['closing'],delta_sold=y['sold']-x['sold'])
    return result
def val(tag,value):
    check(type(value)is int)
    if tag.endswith('sold'):
        return ('+'if tag=='delta_sold'and value>0 else '')+str(value)
    sign='−'if value<0 else '+'if tag in ('net','delta_closing')and value>0 else ''
    return f'{sign}${Decimal(abs(value))/E:.2f}'
def panel(r,d):
    rec=r=='recovery'
    desc=('Buy signal · Price fell below the prior 24-hour low and closed back in that range.' if rec else
          'Buy signal · Price closed above the prior 24-hour high.')
    note=('One smaller trade restored enough to buy 62¢ again. That next trade lost nearly 13¢.'if rec else
          'All 74 extra sales came from smaller purchases. None restored enough for another 62¢ buy.')
    terms=[('price','Price changes','coral'),('conversion','Conversion costs','gold'),('network','Network charges','sky'),('locked','Tied up in accounts','iris')]
    def value(k,el='span'):
        return f'<{el} data-field="{k}">{val(k,d[k])}</{el}>'
    lines=''.join(f'<div><dt style="--tint:var(--{t})">{n}</dt>{value(k,"dd")}</div>' for k,n,t in terms)
    bar=''.join(f'<i style="flex:{abs(d[k])};--tint:var(--{t})"></i>'for k,n,t in [('closing','','mint')]+terms)
    return f"""<section class="sheet" id="{r}" aria-label="{'Recovery'if rec else 'Breakout'} result">
    <div class="balance">
      <div class="small">Spendable from $8.00</div>
      <div class="flex metric"><strong class="big">{value('closing')}</strong><span class="loss">{value('net')}</span></div>
      <div class="bar" aria-hidden="true">{bar}</div>
      <div class="bar-note">{value('sold')} sales · Holding cash would leave $8</div>
      <p class="rule">{desc}</p>
    </div>
    <div>
      <h2>Where the money went</h2>
      <dl>{lines}</dl>
      <p class="explain">Deposits reduce available cash. Some might be recovered later.</p>
    </div>
    <div class="smaller">
      <h2>Trying 42¢ when 62¢ didn’t fit</h2>
      <div class="pair"><div><span class="tag">Ending cash</span>{value('fallback_closing','strong')}</div>
      <div><span class="tag">Sales</span>{value('fallback_sold','strong')}</div></div>
      <div class="change"><span>{value('delta_sold')} sales</span><span class="loss">{value('delta_closing')} in cash</span></div>
      <p class="explain">{note}</p>
    </div></section>"""
def link(url,label,desc,icon):
    return f"""<a href="{url}"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="{icon}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
    <span><strong>{label}</strong><small>{desc}</small></span><span class="arrow" aria-hidden="true">↗</span></a>"""
def report_links(edition):
    page,caption,after,market,day=PAGES[edition]
    block,study,phase={'Morning':(0,'Published-a6b13dd78d89',''),'Afternoon':(3,'MidLive','Noon'),'Guide':(6,'FinalLive','Day')}[edition]
    links={}
    for tag,url in URLS.items():
        n=SOURCES[tag]
        links[url]=digest(exact(LAB/n,PINS[n]))
    def verify(href,saved_check,key,loc,test):
        target=Path(os.path.normpath(DAY/href))
        a=json.loads(exact(LAB/'teams'/saved_check))
        f=target.relative_to(ROOT).as_posix()
        check(test(a) and (a[loc]==f or (key=='html_sha256'and a[loc]==target.name)),saved_check)
        data=exact(target,a[key])
        if '../../'+f in PINS:check(PINS['../../'+f]==a[key])
        links[href]=digest(data)
    verify('Strategies.html','range_view_audit/Live.json','page','location',lambda a:a['verified']is True)
    verify(after,f'after_html_review/After{block}Live.json','page_sha256','location',lambda a:a['verified']is True and a['n']==block)
    verify('../Pip-Checks/'+market,'checks_audit/'+study+'.json','sha256','page',lambda a:a['outcome']=='pass'and not a['display']['issues'])
    if day:
        verify(day,'day_html_review/'+phase+'Live.json','html_sha256','page',lambda a:a['passed']is True and a['scope']=='published data' and a['proof_pinned']is True)
    parts=[link('Strategies.html','Compare the two strategies','Inspect each month and change the cost assumptions.','M3 18L9 11l4 3 8-10 M15 4h6v6'),
        link(after,'After the vote','Compare chart moves and later quotes for the original quantity.','M12 3a9 9 0 1 0 9 9 9 9 0 0 0-9-9z M12 7v5l4 2'),
        link('../Pip-Checks/'+market,'Inside the vote','See which public checks stopped a candidate.','M4 6l2 2 4-4 M13 6h7 M4 14l2 2 4-4 M13 14h7 M13 19h5')]
    if day:parts.append(link(day,'The day in review','Explore the recorded decisions, price coverage and order sizes.','M4 20v-6h3v6z M11 20V4h3v16z M18 20V9h3v11z'))
    else:parts.append(link(URLS['FALLBACK'],'All 24 size comparisons','Read the detailed results for smaller orders and higher costs.','M4 20V9h6v11z M14 20V4h6v16z'))
    return links,''.join(parts)
def build(edition):
    page,caption,*_=PAGES[edition]
    links,reports=report_links(edition)
    font=base64.b64encode(exact(LAB.parent/'pip-marks/dashboard/web/manrope.woff2',FONT)).decode('ascii')
    exact(DAY/'manrope-LICENSE.txt',LICENSE)
    html=exact(G/'page.html').decode('utf8')
    code=exact(G/'page.css').decode('utf8')
    tokens={'STYLE':code,'FONT':font,'EDITION':caption,'PANELS':''.join(panel(k,v)for k,v in history().items()),'REPORTS':reports,**URLS}
    for k,v in tokens.items():
        key='@@'+k+'@@'
        check(html.count(key)==1,key)
        html=html.replace(key,v)
    check('@@'not in html and '<script'not in html.lower())
    return html.encode(),links
def main(args):
    check(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12))
    action,edition,*pins=args
    check(action in ('stage','publish','check')and edition in PAGES and len(pins)==int(action!='stage'))
    page=PAGES[edition][0]
    data,links=build(edition)
    h=digest(data)
    folder=G/('proof-'+h[:12])
    check(folder.resolve()==folder)
    if action=='stage':
        folder.mkdir(exist_ok=True)
        output(folder/page,data)
        output(folder/'Links.json',pack(links))
        output(folder/'Source.json',pack({p:digest(exact(G/p))for p in ('page.html','page.css','Plan.md','render.py','qa.cjs')}))
    check(exact(folder/page,h)==data and exact(folder/'Links.json')==pack(links))
    for p,v in json.loads(exact(folder/'Source.json')).items():exact(G/p,v)
    if action!='stage':
        check(pins==[h])
        proof=json.loads(exact(LAB/'teams/guide_check'/('Stage'+edition+'.json')))
        check(proof['sha256']==h and proof['verified']is True and proof['links']==links)
        for mode in ('shots','all'):
            q=json.loads(exact(folder/(mode+'-stage.json')))
            check(q['pin']==h and q['where']=='stage' and q['mode']==mode and q['layers']==2*q['widths']and q['net']==0)
        if action=='publish':output(DAY/page,data)
        check(exact(DAY/page,h)==data)
    print(action,h,page,len(links))
if __name__=='__main__':main(sys.argv[1:])
