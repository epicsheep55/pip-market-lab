"""Prepare public research summaries and evidence without including any private configuration."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
import base64,csv,hashlib,io,json,re,sys,zipfile
from archive import ROOT,require,dig,write_once
from replay import as_csv
WEB=ROOT/'web'
DIRECTOR=ROOT.parent/'director'
VALID=DIRECTOR/'validation'
APP=ROOT.parent.parent/'pip-horizon'
OUT=ROOT.parents[2]/'outputs'/'Pip-Leap'
DEMO=ROOT/'preview'
def doc(p):return json.loads(p.read_bytes())
def table(p):
    with p.open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def text(p):return p.read_text(encoding='utf-8-sig')
def clean(s):return (json.dumps(s,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026'))
def js(s):return (json.dumps(s,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf8')
def chart(name,length,series):
    path=ROOT/name
    values=defaultdict(list)
    previous={}
    for row in table(path):
        k=row['strategy']
        day=datetime.fromisoformat(row.get('day')or row['day_utc'])
        if k in previous:require((day-previous[k]).days==1)
        previous[k]=day
        values[k].append(int(row['closing_micro']))
    require(len(values)==4 and all(len(v)==length for v in values.values()))
    for s in series:
        if s['case']=='primary':
            require(int(round(s['end']*1e6))==values[s['strategy']][-1],'chart mismatch')
    return values
TEAM={
'edge':('Trading rules','Tested nine rules against cash and market controls. The dip rule depended on one unusually good sale, then lost money on the longer comparison.'),
'creatives':('Creative strategies','Proposed 15 alternatives. A wide lead over peers looked promising on the first group but lost money after six coins changed.'),
'execution':('Execution and costs','Separated the network fee from deposits, checked whole-unit rounding and traced the impact of a resale at a worse price.'),
'signals':('Signal quality','Checked whether a higher score tracked a better later price. Multiple signals can occur at the same time, so the comparison groups them by start.'),
'engineering':('Data and reliability','Reproduced a price conflict and a rounding error at a liquidity threshold. Different quote orders need to produce the same decision.'),
'critics':('Independent review','Challenged missing prices, the selection of surviving coins, vetoes and the effect of removing the best result.'),
'product':('Dashboard and usability','Reviewed how to show waiting votes, missed readings, order limits and the difference between simulated outcomes and account balances.'),
'research':('Market access','Compared market minimums and route constraints. A published minimum alone cannot establish local access or a profitable exit.')}
def teams():
    roster=doc(DIRECTOR/'staffing.json');rows=doc(DIRECTOR/'rounds.json')
    require(len(set(roster['agents']))==128 and roster['workers_with_both_outcomes']==119 and len(rows)==119,'incomplete roster')
    groups=[];seen=set()
    def record(team,role,alias,a,b):return dict(team=team,role=role,alias=alias,first_assignment=a,review_assignment=b)
    listing=[record('Research program','Director','research_director','Coordinate all eight teams','Independently reconcile historical accounts and costs')]
    for team,(title,description)in TEAM.items():
        workers=[x for x in rows if x['team']==team]
        require(len(workers)==(14 if team=='research'else 15))
        listing.append(record(title,'Lead',team,'Assign and supervise specialists','Check team findings and report to the director'))
        for v in workers:
            require(v['task1']and v['task2']and v['outcome1']and v['outcome2'])
            require((team,v['name'])not in seen and re.fullmatch('[a-z0-9_]+',v['name']))
            seen.add((team,v['name']))
            require(all(not re.match(r'[=\s@+\-]',v[h])for h in ('name','task1','task2')))
            listing.append(record(title,'Specialist',v['name'],v['task1'],v['task2']))
        groups.append({'title':title,'body':description,'names':[v['name']for v in workers]})
    require(len(listing)==128)
    return groups,listing
def recorded():
    before=doc(ROOT.parent.parent/'pip-market-qa'/'recorded.json')
    wanted=['BNB','BTC','ETH','SOL','TAO','XRP','ZEC']
    observations=[{'market':z['symbol'],'as_of_utc':datetime.fromtimestamp(z['at'],timezone.utc).isoformat(),'quote':z['quote'],'min_order':z['min_order'],
                    'cap_usd':before['ticket'],'classification':'above cap at parity'}for t in before['teams']for z in t['rows']if z['base']in wanted]
    require(len(observations)==7 and all(z['quote']=='USDT'and z['min_order']==5 and z['cap_usd']==.82 for z in observations))
    return observations
def model():
    main=doc(ROOT/'results/results.json');al=doc(ROOT/'transfer/transfer.json')
    same=doc(VALID/'common.json')
    p=doc(ROOT/'patient/patient.json')
    hist=doc(ROOT/'origins/history.json')if (ROOT/'origins/history.json').exists()else None
    groups,listing=teams()
    cmp=doc(VALID/'reconciliation.json')
    require([cmp[k]['mismatch_count']for k in ('original','transfer')]==[0,0])
    require(len(p)==210 and len(main['results'])==28 and len(al['runs'])==32)
    return {'paths':[chart('results/Daily.csv',730,main['results']),chart('transfer/Transfer-daily.csv',668,al['runs'])],
        'panels':[main['results'],al['runs']],'basket':main['controls']['primary']['seven'],
        'same':[{k:z['primary']['net']/1e6 for k,z in same[v].items()}for v in ('broad','ecosystem')],
        'history':hist,'slow':[z for z in p if z['period']=='all'and z['model']=='primary'],
        'teams':groups,'block':doc(DIRECTOR/'boundaries.json')['cases']},listing
def source_book():
    a=doc(ROOT/'manifest.json')['sources']
    b=table(ROOT/'transfer/Sources.csv')
    c=doc(ROOT/'origins/manifest.json')
    d=table(ROOT/'patient/Price-sources.csv')
    by_name={}
    for key,rows in [('mixed',a),('transfer',b),('origins',c),('monthly',d)]:
        for item in rows:
            name=item.get('file')or (item['name']+'.zip')
            s,h,m=name[:-4].split('-',2)
            require(re.fullmatch('[A-Z]{3,10}USD[TC]',s)and h in ('5m','1h') and re.fullmatch(r'20\d\d-\d\d',m))
            url=f'https://data.binance.vision/data/spot/monthly/klines/{s}/{h}/{name}'
            row=by_name.setdefault(name,{'name':name,'series':s,'bar':h,'month':m,'used_by':'','sha256':item['sha256'],'source':url})
            require(row['sha256']==item['sha256'])
            row['used_by']=(row['used_by']+' '+key).strip()
    return list(by_name.values())
def html(data):
    source=text(WEB/'index.html').replace('Did the strategy travel well?','Did the gains hold up?')
    font=base64.b64encode((APP/'dashboard/web/manrope.woff2').read_bytes()).decode()
    css=text(WEB/'theme.css').replace('__FONT__',font)
    for token,raw in [('__STYLE__',css),('__APP__',text(WEB/'application.js')),('__SOURCE__',clean(data))]:
        require(source.count(token)==1);source=source.replace(token,raw)
    return source.encode('utf8')
if __name__=='__main__':
    data,staff=model()
    print('staff',len(staff),'pairs',len(recorded()),'assets',len(data['same'][0]),'history',bool(data['history']))
    if (ROOT/'origins/manifest.json').exists():print('sources',len(source_book()))
