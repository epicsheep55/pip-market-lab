"""Align labels with controls on reload, Back and Forward in a temporary offline profile."""
from pathlib import Path
from runpy import run_path
from argparse import ArgumentParser
from tempfile import TemporaryDirectory, mkdtemp
from datetime import datetime,timezone
from hashlib import sha256
from decimal import Decimal,ROUND_HALF_UP
import json,re

HERE=Path(__file__).resolve().parent
API=run_path(str(HERE/'verify.py'))
local=API['local']
ready=API['ready']
navigate=API['local_link']
step=API['step']
settle=API['settle']
snap=API['snapshot']
ORIGINAL='eec861eec86879f9b872b6f6ba0ce337735bf306e56c013c563217a415da9c5a'
JS="""const $=id=>document.getElementById(id),
   set=(id,v,type='change')=>{const x=$(id);x.value=v;if(x.value!==String(v))throw new Error(id+' invalid option');x.dispatchEvent(new Event(type,{bubbles:true}))},
   pick=(id,k)=>$(id).querySelector('button[data-key="'+k+'"]').click();"""

def execute(b,code):
    return b.evaluate('(()=>{'+JS+code+'})()')

def usd(value,sign=False):
    if value is None:return '—'
    d=Decimal(str(value))
    money=abs(d).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
    return ('−' if d<0 else '+' if d>0 and sign else '')+f'$'+format(money,',.2f')

def expected(data,key):
    group,fees,rule=key.split('/')
    base=8 if group!='sectors' else 40000
    comp='Cash' if base==8 else ('cash' if rule=='spy' else 'spy')
    record=data['chart'][key]
    other=data['chart']['/'.join((group,fees,comp))]
    assert [x[0]for x in record['points']]==[x[0]for x in other['points']]
    points=['Start · '+usd(base)+' vs '+usd(base)]
    for (ym,a),(_,b) in zip(record['points'],other['points']):
        y,m=ym.split('-')
        date='Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[int(m)-1]+' '+y
        points.append(date+' · '+usd(a)+' vs '+usd(b))
    return usd(record['terminal_usd']),usd(record['net_usd'],True)+' net',points

def read(b,part):
    if part=='chart':
        return execute(b,"""return {size:$('size').querySelector('[aria-pressed=true]').dataset.key,
           start:$('start').value,fees:$('fees').value,rule:$('rule').value,
           month:+$('month').value,max:+$('month').max,
           last:$('last').textContent,net:$('delta').textContent,hover:$('hover').textContent,aria:$('month').getAttribute('aria-valuetext')}""")
    return execute(b,"""const p="""+json.dumps(part)+""";
        return {query:$(p+'-find').value,filter:$(p+'-filter').value,count:$(p+'-count').textContent,
          labels:Array.from($(p+'-body').rows,r=>r.cells[0].firstChild.textContent)}""")

def valid(data,part,v):
    if part=='chart':
        key='/'.join((v['start'] if v['size']=='8' else 'sectors',v['fees'],v['rule']))
        if key not in data['chart']:return False
        end,net,months=expected(data,key)
        return (v['last']==end and v['net']==net and v['month']<len(months) and v['max']==len(months)-1
            and v['hover']==v['aria']==months[v['month']])
    rows=data['tw' if part=='tw' else 'news']['rows']
    query=v['query'].strip().casefold()
    code=v['filter']
    def included(row):
        if code=='all':return True
        if part=='nw':return row[6]==code
        if code=='leaders':return bool(row[6])
        if code=='gap':return row[3] is None
        return row[2]==code
    chosen=[r for r in rows if included(r) and query in ' '.join(r[:3]).casefold()]
    if not chosen:return v['count'] in ['0 of 0',f'0 of {len(rows):,}'] and len(v['labels'])==1 and 'No matching' in v['labels'][0]
    n=re.fullmatch(r'([\d,]+)–([\d,]+) of ([\d,]+)',v['count'])
    if not n:return False
    start,end,total=(int(x.replace(',',''))for x in n.groups())
    return (total==len(chosen) and (start-1)%10==0 and 0<start<=total and end==min(start+9,total)
       and v['labels']==[r[0 if part=='tw' else 1] for r in chosen[start-1:end]])

CASES=[
('tw','prices','tw',"""set('tw-find','2330','input');"""),
('nw','news','nw',"""set('nw-find','TSEM','input');"""),
('chart','overview','pair',"""pick('size','8');set('start','2024-01');set('rule','Pair');set('fees','Ticket');set('month',15,'input');"""),
('chart','overview','large',"""pick('size','40000');set('rule','equal');set('fees','stress');set('month',86,'input');"""),
('tw','prices','gap',"""set('tw-find','','input');set('tw-filter','gap');$('tw-next').click();"""),
('nw','news','dates',"""set('nw-find','','input');set('nw-filter','Check dates');""")]

def check(b,url,home,data,out,width):
    log={'width':width,'cases':{},'failures':[],'captures':{}}
    for part,route,name,code in CASES:
        target=url+'#'+route
        b.call('Page.navigate',url=target)
        ready(b,target)
        API['reload_document'](b,target)
        execute(b,code)
        settle(b)
        states={}
        def record(label):
            info=read(b,part)
            ok=valid(data,part,info)
            states[label]={'controls_match_display':ok,**info}
            if not ok:log['failures'].append(name+'/'+label)
            if name=='pair' and label in ('before','back'):
                log['captures'].update(snap(b,out,name+'-'+label,width))
        record('before')
        assert states['before']['controls_match_display'],states
        navigate(b,home,True)
        step(b,-1,target)
        record('back')
        step(b,1,home)
        step(b,-1,target)
        record('second-back')
        API['reload_document'](b,target)
        record('reload')
        log['cases'][name]=states
    return log

def run(source,checker=check,tag='control-history'):
    assert __debug__
    if str(source).startswith(('//','\\\\')) or '://' in str(source):raise ValueError('Local files only')
    source=Path(source).resolve(strict=True)
    if source.is_dir():source=source/'Pulse.html'
    assert source.name=='Pulse.html' and source.is_file() and not source.is_symlink()
    raw=source.read_bytes()
    sha=sha256(raw).hexdigest()
    if source.parent==HERE/'eec861ee':assert sha==ORIGINAL
    local('critic/verify.py')['run'](raw)
    data=json.loads(raw.decode('utf8').split('id="package"',1)[1].split('>',1)[1].split('</script>',1)[0])
    assets={**local('../wrap.py')['pages'](),'Pulse.html':raw}
    prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+tag+'-'+sha[:8]+'-'
    out=Path(mkdtemp(dir=HERE/'runs',prefix=prefix))
    print('Receipt',out.relative_to(HERE).as_posix(),flush=True)
    receipt={'hashes':{k:sha256(v).hexdigest()for k,v in assets.items()},'tests':[],'status':'incomplete'}
    try:
        with TemporaryDirectory(dir=HERE,prefix='local-files-')as tmp:
            root=Path(tmp)
            for name,contents in assets.items():(root/name).write_bytes(contents)
            url=(root/'Pulse.html').as_uri()
            home=(root/'Pip.html').as_uri()
            for width in (390,1366):
                with TemporaryDirectory(dir=HERE,prefix='blank-') as profile:
                    b=local('../browser.py')['LocalBrowser'](str(Path(profile)/'empty'))
                    try:
                        b.start()
                        b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
                        b.allowed={url,home,*(url+'#'+route for route in (*API['ROUTES'],'twse'))}
                        b.viewport(width)
                        test=checker(b,url,home,data,out,width)
                        b.check()
                        assert not b.events['Page.windowOpen'] and not b.events['Network.loadingFailed']
                        assert not any(e['type'] in ('error','assert')for e in b.events['Runtime.consoleAPICalled'])
                        test.update(external_requests=0,console_errors=0)
                        receipt['tests'].append(test)
                        print(width,'failures',test['failures'],flush=True)
                    finally:b.close()
        receipt['status']='failed' if any(t['failures']for t in receipt['tests']) else 'passed'
        return receipt
    finally:
        (out/'Receipt.json').write_bytes((json.dumps(receipt,indent=2,ensure_ascii=False)+'\n').encode('utf8'))

if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('--source',default=HERE/'eec861ee/Pulse.html')
    raise SystemExit(int(run(parser.parse_args().source)['status']!='passed'))
