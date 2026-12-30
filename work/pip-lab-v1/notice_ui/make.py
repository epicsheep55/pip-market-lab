"""Make offline editions from earlier redacted totals only. No operational imports."""
from pathlib import Path
from datetime import datetime,UTC
from decimal import Decimal
import json,sys,hashlib,re,runpy,base64
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
WORK=LAB.parents[1]
DAY=WORK/'outputs/Pip-Day'
PINS={
  "notice/Plan.md": "3f81c898a33264c2dda0b40162fbebe4183970bad2ccea89afe6185c28f3e421",
  "notice/Design.json": "5bbf858a3a8f17022a5860f3ef50144e8477e31f63d6d3a12cf082938f0f5d2a",
  "teams/notice_join/Review.md": "b505a55690a2d97f6af1cfc6a9b5c4404bf992dce27c2ff174a3a2e75a39de66",
  "sol_difference/README.md": "6ca87c0f5707807bd0af2d25bbacca18c7d97d16064a707c55d6f604c409bb18",
  "sol_difference/Prices.json": "b7431b5110452df8a26c8bf4173184e75bfe10bfb3c46e748b3b563fcb26932f",
  "teams/sol_movement/Costs.md": "f8fb2fa316995b68b085c351580cc57883b37a078dcf2271828fd8b4ac2554eb",
  "warning_age/README.md": "e1be247833069be2e0e64273cbfceca65bbf5ef8d790fa0570f6c766675bde47",
  "quote_window/README.md": "7b874b94cb55b0a017cfe103ccb1280e0c81ef62fa01b2626e7f4cebe5ac6474",
  "sol_notice/v5/README.md": "05f0ad0d2cfe82574f750c52507c05a282c06ee52c83ac394de03b63629c694b",
  "entry_clock/README.md": "5d96b132770dd1d870f3e7236cebd1a655820f0689c65fd811f948b9f3d55fe3",
  "teams/notice_ui_check/verify.py": "184de58751a437cfc6cb24bda1d65a94132af382765dd5ab0260b16f72eeae5d"
}
FONT='8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e'
LICENSE='638bcd49dc65d44e9b7c427147ace7929dce7f1b51ea36c841c00c1fd500df21'
ED={0:'FirstChecks.html',1:'EarlyChecks.html',3:'MiddayChecks.html',6:'TradeChecks.html'}
COLS=dict(total='Approved',first='First',repeat='Repeat',old='Older price',sol='SOL mismatch',unresolved='Other or invalid',missing='Missing or multiple')
LABELS={'early':'Earlier reviews','new':'New reviews'}
def need(test,why='unverified detail'):
    if not test:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(p,h=None):
    need(p==p.resolve()and p.is_relative_to(WORK) and p.is_file() and p.stat().st_size<=2000000)
    b=p.read_bytes()
    if h:need(sha(b)==h,'input changed')
    return b
def fixed(p):return raw(LAB/p,PINS[p])
def jdata(p):return (json.dumps(p,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def save(p,b):
    need(p==p.resolve()and (p.is_relative_to(HERE) or (p.parent==DAY and p.name in ED.values())))
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    need(raw(p)==b,'existing copy differs')
def sources():
    for n in PINS:fixed(n)
    return {n:sha(raw(HERE/n))for n in ('layout.html','look.css','make.py','qa.cjs','Plan.md')}
def independent():
    fixed('teams/notice_ui_check/verify.py')
    return runpy.run_path(str(LAB/'teams/notice_ui_check/verify.py'))['check']
def clock(t):return datetime.fromtimestamp(t,UTC).strftime('%H:%M')
def span(rows):return clock(rows[0]['from_utc'])+'–'+clock(rows[-1]['until_utc'])
def split(p):
    z=p['counts']
    v=z['all']
    total=sum(v.values());first=sum(z['first'].values());repeat=sum(z['repeat'].values())
    need(total==first+repeat)
    return dict(total=total,first=first,repeat=repeat,old=v['old'],sol=v['sol'],unresolved=v['unresolved'],missing=v['absent']+v['ambiguous'])
def plus(rows):return {col:sum(split(p)[col]for p in rows)for col in COLS}
def row(k,name,title,c):
    cells=''.join(f'<td data-col="{col}" data-name="{label}">{c[col]}</td>'for col,label in COLS.items())
    return f'<tr data-{k}="{name}"><th scope="row">{title}</th>{cells}</tr>'
def section(name,rows):
    c=plus(rows);t=c['total'];old=c['old'];sol=c['sol'];n=c['unresolved']+c['missing']
    need(t==old+sol+n and c['first']+c['repeat']==t)
    bars=''.join(f'<i class="{color}bar" style="width:{100*num/t:.6f}%"></i>'for num,color in ((sol,'sol'),(old,'old'),(n,'unknown')) if num)
    count='approval'if t==1 else 'approvals'
    headline=('One approval'if t==1 else 'No approvals'if t==0 else f'{t} approvals')
    answer=(f"{sol+old} of {t} stopped before signing." if sol+old>0 else "No approval to check in this period." if not t else "The notices do not establish what happened.")
    tile=(f'<article class="card" data-group="{name}" aria-label="{LABELS[name]}, {headline}">'
          f'<div class="cardhead"><b>{LABELS[name]}</b><span>{span(rows)} UTC</span></div>'
          f'<div class="numbers"><strong>{t}</strong><span>{count} · {c["first"]} first · {c["repeat"]} repeat</span></div>'
          f'<div aria-hidden="true" class="rail">{bars}</div><div class="counts">'
          f'<span class="s"><b>{sol}</b> SOL mismatch</span><span class="o"><b>{old}</b> Older price</span>'
          f'<span class="u"><b>{n}</b> Unclassified</span></div><p class="outcome">{answer}</p></article>')
    table='<tbody>'+''.join(row('period',p['i'],span([p]),split(p))for p in rows)+row('total',name,LABELS[name],c)+'</tbody>'
    return tile,table
def illustration():
    records=json.loads(fixed('sol_difference/Prices.json'))['rows']
    guide=fixed('sol_difference/README.md')
    need(b'9.535044' in guide)
    texts=[]
    for tag,bridge,track,title in [('target',0,0,'Token account'),('bridge',1,0,'With bridge'),('tracker',0,90,'With tracker'),('both',1,90,'With bridge and tracker')]:
        r,=[v for v in records if (v['destination'],v['entry_fee'],v['bridge'],v['tracker'])==(165,50000,bridge,track)]
        amount=(293*(1+bridge)+(128+track if track else 0))*2575
        need(amount==r['setup'])
        val=Decimal(amount)*Decimal('0.000006')
        need((tag=='both')==(val>Decimal('9.535044'))==(r['last_cent']<6000))
        tone='above' if tag=='both' else 'below'
        texts.append(f'<div class="cost {tone}"><div class="line"><span>{title}</span><b><span data-cost="{tag}">{val:.5f}</span>¢</b></div>'
                     f'<div aria-hidden="true" class="bar"><span style="width:{100*val/14:.6f}%"></span></div></div>')
    return ''.join(texts)
def group_sources(n,hashes):
    need(n in ED and len(hashes)==n+1)
    rows=[]
    for i,h in enumerate(hashes):
        need(re.fullmatch('[0-9a-f]{64}',h))
        v=json.loads(raw(LAB/f'notice/Period-{i}.json',h));rows.append(v)
        need(v['i']==i and v['method']==PINS['notice/Design.json'])
        q=json.loads(raw(LAB/f'approval_path/Block-{i}.json',v['public']))
        need(q['index']==i and (q['start'],q['end'])==(v['from_utc'],v['until_utc']))
        need(q['pin']==json.loads(fixed('notice/Design.json'))['inputs']['parent'])
        counts=split(v);need(counts['total']==q['result']['approvals'] and counts['first']==q['result']['pools'])
    if n==6:
        final=json.loads(raw(LAB/'notice/Summary.json'))
        need(final['hashes']==[h+'/'+v['public']for h,v in zip(hashes,rows,strict=True)])
        for label,group in [('earlier',rows[:2]),('new',rows[2:])]:
            for kind,split_part in final[label].items():
                need(split_part=={k:sum(v['counts'][kind][k]for v in group)for k in group[0]['counts'][kind]})
    return rows
def compose(n,hashes):
    local=sources()
    rows=group_sources(n,hashes)
    raw(DAY/'manrope-LICENSE.txt',LICENSE)
    font=base64.b64encode(raw(LAB.parent/'pip-marks/dashboard/web/manrope.woff2',FONT)).decode()
    cards,body=zip(*(section(k,z)for k,z in (('early',rows[:2]),('new',rows[2:]))if z))
    links={'notice/Plan.md':'Message matching','warning_age/README.md':'Carried warning','quote_window/README.md':'Price timing',
           'sol_difference/README.md':'Setup math','teams/notice_join/Review.md':'Independent check'}
    urls={'../../work/pip-lab-v1/'+p:PINS[p]for p in links}
    link_html=''.join(f'<a href="../../work/pip-lab-v1/{p}">{text}</a>'for p,text in links.items())
    urls["Morning.html"]="824ad9a5c063d23739ba021cd087d1d0c200cdda3d621abc93c223a58e11511f"
    raw(DAY/"Morning.html",urls["Morning.html"])
    link_html='<a href="Morning.html">Strategy guide</a>'+link_html
    src=raw(HERE/'layout.html').decode()
    for tag,txt in dict(STYLE=raw(HERE/'look.css').decode(),FONT=font,UNTIL=clock(rows[-1]['until_utc']),
            GRID='one' if len(cards)==1 else 'two',TILES=''.join(cards),TABLE=''.join(body),COSTS=illustration(),LINKS=link_html).items():
        need(src.count('@@'+tag+'@@')==(2 if tag=='UNTIL'else 1),'marker '+tag)
        src=src.replace('@@'+tag+'@@',txt)
    need('@@'not in src and '<script'not in src and 'https:'not in src and 'http:'not in src)
    b=src.encode()
    proof=independent()(b,rows)
    need(proof['verified'] and proof['html_sha256']==sha(b))
    return b,dict(Inputs=dict(local=local,periods=hashes,source=PINS,license=LICENSE,font=FONT),Audit=proof,Links=urls)
def build(task,n,hashes,h=None):
    page,proof=compose(n,hashes);pin=sha(page);name=ED[n]
    box=HERE/('preview-'+pin[:12]);need(box==box.resolve()and box.parent==HERE)
    if task=='stage':
        box.mkdir(exist_ok=True)
        for k,v in proof.items():save(box/(k+'.json'),jdata(v))
        save(box/name,page)
    else:
        need(pin==h)
        for k,v in proof.items():need(raw(box/(k+'.json'))==jdata(v))
        raw(box/name,pin)
        for mode in ('shots','all'):
            x=json.loads(raw(box/(mode+'-stage.json')))
            need(x['hash']==pin and x['mode']==mode and x['where']=='stage'and x['network']==0 and x['widths']==(3 if mode=='shots'else 25))
        if task=='publish':save(DAY/name,page)
        else:need(task=='verify')
        live=raw(DAY/name,pin)
        need(independent()(live,group_sources(n,hashes))==proof['Audit'])
        save(box/'Live.json',jdata(proof['Audit']))
    print(task,pin,name)
    print(proof['Audit']['groups'])
if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site)
    task,n,*args=sys.argv[1:]
    if task=='stage':build(task,int(n),args)
    else:build(task,int(n),args[1:],args[0])
