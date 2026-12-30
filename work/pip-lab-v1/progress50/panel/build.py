"""Render and validate a self-contained offline progress review with local evidence."""
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime,timezone
import csv,json,hashlib,sys,os,re
here=Path(__file__).resolve().parent
root=here.parent
base=root.parents[2]
out=base/'outputs/Pip-Strategies'
target=out/'Breakdown.html'
assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
def offline(name,args):
    if name.startswith(('socket.','os.system','subprocess.','os.startfile')):raise RuntimeError('offline only')
sys.addaudithook(offline)
book={}
def sha(b):return hashlib.sha256(b).hexdigest()
def src(f):
    p=root/f
    assert p==p.resolve() and p.is_file()and p.is_relative_to(root)
    b=p.read_bytes()
    assert book.setdefault(f,sha(b))==sha(b)
    return b
def rows(name):return list(csv.DictReader(src(name).decode('utf-8-sig').splitlines()))
def obj(f):return json.loads(src(f))
def write_once(p,b,save):
    assert p==p.resolve() and p.parent in (out,here)
    if save and not p.exists():
        with p.open('xb')as fp:fp.write(b)
    assert p.read_bytes()==b
def href(f,folder):
    src(f)
    dest=os.path.relpath(root/f,folder).replace(os.sep,'/')
    assert ':'not in dest and (folder/dest).resolve()==root/f
    return dest
def valid():
    main=obj('Agreement.json')
    assert main['fields']==4200 and main['rows']==200
    for f,h in main['sha'].items():assert sha(src(f))==h
    assert sha(src('Sales.csv'))==obj('Screen.json')['trades'] and not obj('Screen.json')['passed']
    for d in ('transfer','leaveout'):
        rec=obj(d+'/Agreement.json')
        pin=rec.get('own',rec.get('source'))
        assert sha(src(d+'/Receipt.json'))==pin
        group=obj(d+'/Receipt.json')
        assert sha(src(d+'/Accounts.csv'))==(group.get('files')or group)['Accounts.csv' if d=='transfer' else 'accounts']
def keyed(name,*cols):
    r=rows(name)
    v={tuple(x[c]for c in cols):x for x in r}
    assert len(v)==len(r)
    return v
def subset(r,fields):return {x:r[x]for x in fields.split()}
def raw(f):
    return src('panel/'+f).decode('utf8')
def build(folder):
    valid()
    original=obj('evidence/Steps.json')
    revised=obj('evidence/round3/Steps.json')
    queue=obj('evidence/round3/Queue.json')
    assert len(queue)==5 and [q['done']for q in queue]==[0,6,1,3,2] and [q['total']for q in queue]==[100,7,2,4,2]
    roles={'evidence':'Evidence','costs':'Costs','robustness':'Dependence','ideas':'New ideas','execution':'Execution'}
    teams={}
    names={'original':'Original selection'}
    seen=set()
    for group,label in roles.items():
        people=obj(group+'/Team.json')
        assert len(people)==10 and len({r['id']for r in people})==10
        for item in people:
            assert item['team']==group and 0<=item['done']==item['total']and item['total']>0
            dest=group+'/'+item['file']
            assert dest not in seen
            seen.add(dest)
            item['file']=href(dest,folder)
            names[group+'/'+item['id']]=item['title']
        teams[group]=dict(title=label,task=original['work']['teams'][group],people=people,
           links=[[label,href(group+path,folder)]for label,path in (('Team record','/Review.md'),('Follow-up 1','/round2/Review.md'),('Follow-up 2','/round3/Review.md'))])
    assert len(seen)==50
    for item in queue:
        assert item['team']in roles and item['id']==teams[item['team']]['people'][0]['id']
        item['file']=href(item['file'],folder)
        if item['team'] in ('robustness','ideas','costs','execution'):
            item['followup']=href(item['team']+'/round4/Review.md',folder)
    accounts=keyed('Accounts.csv','rule','span','micro')
    rerank=keyed('leaveout/Accounts.csv','period','omitted','rule','micro')
    change=keyed('transfer/Accounts.csv','period','rule','micro')
    months=keyed('evidence/round2/Monthly.csv','rule','span','micro')
    choices=['original','robustness/omit_jump','costs/impulse']
    plots={k:[]for k in choices}
    stamp=lambda s:int(datetime.fromisoformat(s).timestamp())
    for item in rows('Sales.csv'):
        if item['span']=='all' and item['micro']=='0' and item['rule']in choices:
            chart=plots[item['rule']]
            assert D(item['net'])+(D(chart[-1][1])if chart else D(8))==D(item['settled'])
            chart.append([stamp(item['exit']),item['settled']])
    methods=[]
    for key in choices:
        main=accounts[key,'all','0']
        q=original if key=='original'else revised['candidates'][key]
        month=months[key,'all','0']
        assert q['sample']['sales']==int(main['sales'])==len(plots[key])
        assert D(plots[key][-1][1])==D(main['cash']) and int(month['full_months'])==16
        assert D(main['cash'])-8==D(month['net_usd'])
        costs={k:subset(accounts[key,'all',k],'sales cash no_best no_asset drawdown passive positive')for k in ('0','200','310','3100')}
        assert q['goals']['passed']==(1 if key=='original'else 3)
        assert len(q['bars'])==2 and all(D(b['end_usd'])==D(exp) for b,exp in zip(q['bars'],[costs['200']['cash'],main['no_best']],strict=True))
        assert all(float(b['fill_percent'])==min(100,float(b['percent']))for b in q['bars'])
        assert D(main['no_asset'])<8 and D(main['cash'])>8
        omits={s:r['cash']for (p,s,k,x),r in rerank.items()if p=='full'and k==key and x=='0'}
        assert len(omits)==7 and D(omits['ZEC'])<8
        methods.append(dict(rule=key,goals=q['goals'],bars=q['bars'],sample=q['sample'],prices=costs,plot=plots[key],
            reranked=omits,months=int(month['gained']),early=change['early',key,'0']['cash'],recent=accounts[key,'recent','0']['cash'],
            gain=main['total_net'],biggestCoin='ZEC',lostCoin=main['asset_gain']))
    assert D(methods[1]['prices']['0']['cash'])==max(D(r['cash'])for (k,s,x),r in accounts.items() if s=='all'and x=='0')
    summary=[]
    for (k,s,fee),r in accounts.items():
        if s!='all' or fee!='0':continue
        summary.append(dict(rule=k,title=names[k],team=k.split('/')[0],sales=int(r['sales']),
                 cash=r['cash'],extra=accounts[k,s,'200']['cash'],no_best=r['no_best'],
                 no_asset=r['no_asset'],recent=accounts[k,'recent','0']['cash']))
    assert len(summary)==25 and all(D(v['no_asset'])<8 for v in summary)
    sources=[('Method','Plan.md'),('200 account checks','Agreement.json'),('Earlier year','transfer/README.md'),
             ('Remove one coin','leaveout/README.md'),('Monthly results','evidence/round2/Review.md'),
             ('Trading limits','execution/round3/Review.md'),('Cost breakdown','costs/round3/Review.md')]
    return dict(methods=methods,teams=teams,queue=queue,results=summary,review='2026-12-29',
        start=stamp('2025-08-01T00:00Z'),end=stamp('2026-12-28T00:00Z'),
        sources=[[title,href(f,folder)]for title,f in sources])
def render(folder):
    facts=build(folder)
    page=raw('view.html').replace('@@CSS@@',raw('screen.css')).replace('@@FACTS@@',json.dumps(facts,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')).replace('@@APP@@',raw('interact.js'))
    assert '@@'not in page and 'default-src' in page and page.count('<script')==2
    assert not re.search(r'\b(?:https?://|file:/|[a-zA-Z]:\\|fetch\s*\(|XMLHttpRequest)',page)
    return page.encode()
def main(cmd,*pins):
    assert cmd in ('preview','release','verify')
    d=render(here)
    f=render(out)
    proof=dict(files=book,code=sha(Path(__file__).read_bytes()),preview=sha(d),release=sha(f))
    record=(json.dumps(proof,indent=2,sort_keys=True)+'\n').encode()
    if cmd!='preview':assert list(pins)==[sha(d),sha(f),sha(record)]
    write_once(here/('Draft-'+sha(d)[:12]+'.html'),d,cmd=='preview')
    write_once(here/('Delivery-'+sha(f)[:12]+'-'+sha(record)[:12]+'.json'),record,cmd=='preview')
    if cmd!='preview':write_once(target,f,cmd=='release')
    print(sha(d),sha(f),sha(record))
    print(len(book),'local source files',len(f),'bytes')
if __name__=='__main__':main(*sys.argv[1:])
