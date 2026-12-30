"""An offline work index. Check each requested contribution against a saved team record."""
import json,re,hashlib,csv,io,base64,time
from pathlib import Path
from collections import Counter,defaultdict
from archive import dig,ROOT,require,write_once
from summary_data import clean,as_csv,js
DEPT=ROOT.parent
OFFICE=DEPT/'director'
OUT=ROOT.parents[2]/'outputs/Pip-Leap/Teams'
STAGE=ROOT/'crew-check'
FRONT=ROOT.parents[1]/'pip-marks/dashboard/web'
def load(p):
    require(p.resolve()==p and p.is_file()and p.stat().st_size<=2100000,'unexpected log')
    return json.loads(p.read_bytes())
def as_text(s):
    require(isinstance(s,str)and s.strip()and len(s)<300 and not any(x in s for x in ('\\','http:','https:','<','>','\n','\r','`')),'unsafe label')
    return s.strip()
DESKS={
 'edge':('Trading rules','Tested entry and exit timing against cash and passive holdings.','The low-volatility rule lost money in both groups over the same dates, including with zero fees.'),
 'creatives':('New ideas','Designed alternatives to the original momentum votes.','Five label shifts kept the same planned switches and changed the chosen coin. This helps separate the choice of asset from the decision to switch.'),
 'signals':('Market signals','Examined whether the tenth vote adds information.','A fair comparison fixes the coin scoring 10 and a peer scoring 9 before either later price arrives. Lost comparisons stay missing.'),
 'execution':('Trading costs','Separated spread, transaction costs and account deposits.','On the $0.723662 illustration, an unchanged token price still leaves $0.029263 in modeled costs. Tied-up deposits are counted separately.'),
 'research':('Access and data','Checked the limits of published market and venue information.','The seven saved popular spot pairs showed 5 USDT minimums. A passing ballot alone cannot make a $0.82 ticket eligible.'),
 'engineering':('Software checks','Tested timing, invalid numbers and failed market updates.','Replaying 19 prior public packets produced identical outputs for 9,641 coin records in sequential and four-thread modes.'),
 'critics':('Independent challenges','Looked for overfitting, missing observations and misleading comparisons.','The best positions of four monthly rules overlapped for 8,040 hours. One rally affected all of them.'),
 'product':('Dashboard','Separated completed votes, eligibility and measured price outcomes.','The price report identifies the starting ask and later bid. Each check can be read separately from the estimated cost.')
}
def report_file(team,n):
    name='r13-14'if n in (13,14)else'r16-17'if n in (16,17)else'r'+str(n)
    return DEPT/team/(name+'.json')
def records():
    roster=load(OFFICE/'staffing.json')
    prefix='/root/research_director'
    people=set(roster['agents'])
    require(len(people)==len(roster['agents'])==128 and prefix in people)
    tasks=[];receipts=[];teams=[];seen=set()
    for team,(label,goal,truth) in DESKS.items():
        head=prefix+'/'+team
        require(head in people)
        staff=sorted(k.split('/')[-1]for k in people if k.startswith(head+'/'))
        require(len(staff)==(14 if team=='research'else 15)and len(set(staff))==len(staff))
        require(all(re.fullmatch(r'[a-z0-9_]{1,46}',name) for name in staff))
        teams.append(dict(key=team,label=label,goal=goal,finding=truth,members=staff))
        for n in range(10,18):
            path=report_file(team,n);raw=path.read_bytes()
            data=load(path)
            if isinstance(data,dict):data=data['r'+str(n)]
            require(len(data)==len(staff) and sorted(z['name']for z in data)==staff,'roster '+team)
            code=dig(raw)
            receipts.append(dict(team=team,round=n,count=len(data),report=path.name,sha256=code))
            for row in data:
                require(set(row)=={'name','task','outcome'} and row['outcome'].strip())
                task=as_text(row['task'])
                key=team,row['name'],n;require(key not in seen);seen.add(key)
                require(task[:1]not in '=+-@\t')
                digest=dig(json.dumps(row,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode())
                tasks.append(dict(team=team,round=n,alias=row['name'],assignment=task,record_hash=digest))
    require(len(tasks)==952 and len(teams)==8 and len(receipts)==64)
    require(Counter((r['team'],r['alias']) for r in tasks).most_common(1)[0][1]==8)
    return dict(teams=teams,tasks=tasks,receipts=receipts)
def encode(data):
    raw=(ROOT/'crew.html').read_text(encoding='utf-8')
    sheet=(ROOT/'comparison/vote.css').read_text().replace('__FONT__',base64.b64encode((FRONT/'manrope.woff2').read_bytes()).decode())
    return raw.replace('__CSS__',sheet).replace('__REQUESTS__',clean(data)).encode()
def publish(mode):
    require(mode in ('preview','publish'))
    data=records()
    out={'Teams.html': encode(data),'Contributions.csv':as_csv(data['tasks']),
        'Report-checksums.csv':as_csv(data['receipts']),'Manrope-license.txt':(FRONT/'manrope-LICENSE.txt').read_bytes()}
    out['SHA256SUMS.txt']=''.join(f'{dig(b)}  {k}\n'for k,b in sorted(out.items())).encode()
    folder=OUT if mode=='publish'else STAGE
    require(folder.resolve()==folder);folder.mkdir(exist_ok=True)
    for name,b in out.items():
        p=folder/name
        require(p.resolve()==p and p.parent==folder)
        if mode=='publish':require(b==(STAGE/name).read_bytes());write_once(p,b)
        else:p.write_bytes(b)
        require(p.read_bytes()==b)
    print(mode,'team checks',len(data['tasks']),len(data['receipts']),dig(out['Teams.html']))
if __name__=='__main__':
    import sys
    if sys.argv[1]=='data':
        rows=records()
        print(len(rows['tasks']),len(set((s['team'],s['alias'])for s in rows['tasks'])))
    else:publish(sys.argv[1])
