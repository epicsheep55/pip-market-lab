"""Archived chronology, sealed role calendars and previous nominal evidence for PIP-206."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
from hashlib import sha256
import csv,io,json,math,sys

ROOT=Path(__file__).resolve().parent
LEAD=ROOT.parent
TEAMS=LEAD.parent
EARLY=TEAMS/'growing_book'
LATE=TEAMS/'later_growth'
CONTRACT=TEAMS/'moving_size'/'Schema.md'
SCOPE='22cfba590707261909b0420222077b187c97faba58106e2d3f302a424b1c73dc'
FIELDS='f015218a97f1b1bcad93be0af1129c146b7dfcaab8823a70d812da4bcdb1eb9f'
RECEIPTS={
    EARLY:('e8548e1e84a382c024571dd185978025eec28f07e956b308b1f4bde34ef526c0',
           '39b82412f7a772bcc2426010a7119276cd0bee3e1d571bfc2490bbe755f8ef55',
           '690b3c02b6f29062dd7b21a43bf9bf4eb3b7ec60dc5c88ab891c22322e32d51d'),
    LATE:('1cd800d6f04584b2c99c27a2f121f011abafae5c1f85b8a0c4b70a55f623fc3b',
          '655b7e887e86d457355cc6f2d160fe9cf66f3b56be8a57e647aa091bbde103b5',
          '2e1e098ff3a2abbf1d9e8e2ba4ff155876d0c0f3609b66b8fabcb8737badbb87')}
H=3600
DAY=24*H
CENT=10000
MICRO=1000000
OLD=8*MICRO
NOMINAL=620000
LOW=420000
FEES={'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}
COST_MAP={'standard':'standard','higher':'stress','lower':'lower'}
SIZING={'moving':'Growth','flat':'Flat'}
PHASES=('explore','validation','later','extension')
ORDER=PHASES[1:]
EDGES=('2024-08','2025-08','2026-02','2026-08','2026-12')
MONTHS=tuple([f'2025-{x:02d}' for x in range(8,13)]+[f'2026-{x:02d}' for x in range(1,12)])
ROLE=range(1,13)
DURATION=(24,12,24,12,48,12,24,24,12,96,24,24)
SYMBOLS={k+'USDT' for k in 'BNB BTC ETH SOL TAO XRP ZEC'.split()}

def must(test,why='invariant'):
    if not test:
        raise ValueError(why)

def runtime():
    must(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated)

def stamp(label):
    return int(datetime.fromisoformat(label+'-01').replace(tzinfo=timezone.utc).timestamp())

def month(sec):
    return datetime.fromtimestamp(sec,timezone.utc).strftime('%Y-%m')

def following(m):
    return month(stamp(m)+32*DAY)

def earlier(m):
    return month(stamp(m)-DAY)

def reader(path,pin=None):
    must(path.resolve()==path and path.is_relative_to(TEAMS) and path.is_file(),'unsafe '+path.name)
    b=path.read_bytes()
    if pin:
        must(sha256(b).hexdigest()==pin,'changed '+path.name)
    return b

def hash_of(path):
    return sha256(reader(path)).hexdigest()

def bytes_for(obj):
    return (json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()

def fingerprint(obj):
    return sha256(bytes_for(obj)).hexdigest()

def save(name,obj):
    dest=ROOT/name
    must(dest.resolve()==dest and dest.parent==ROOT)
    b=bytes_for(obj)
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(b)
    must(reader(dest)==b,'preserve first '+name)
    return sha256(b).hexdigest()

def read_csv(raw):
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))

def window(phase):
    i=PHASES.index(phase)
    return tuple(stamp(v) for v in EDGES[i:i+2])

def stage(label):
    return next(p for p in ORDER if window(p)[0]<=stamp(label)<window(p)[1])

def audit_source(book,phase,role):
    a,b=window(phase)
    n=DURATION[role-1]
    must(book['role']==role and book['earliest']==a and book['right']==b and book['duration']==n)
    audit=book['audit']
    must(audit['unreviewed']==0 and audit['reviews']==(b-a)//(6*H),'review coverage')
    must(audit['reviews']==audit['no_signal']+audit['signals'])
    prev=a-1
    equity=OLD
    counts=Counter()
    for e in book['events']:
        d,x,y=e['decision'],e['entry'],e['observed']
        r=e['ratio']
        must(e['symbol'] in SYMBOLS and e['kind'] in ('time','stop'),'missing or unknown price')
        must(d%(6*H)==0 and d>prev and x==d+H and x<=y and y%H==0 and x+n*H<b,'native timing')
        must(type(r)==float and math.isfinite(r) and r>0,'native ratio')
        if e['kind']=='stop':
            must(y<x+n*H and r<=.85,'stop after horizon')
        else:
            must(y==x+n*H,'duration')
        limit=min(820000,equity//10)
        stake=min(NOMINAL,(limit-6200)//CENT*CENT)
        must(stake==e['native'] and stake>=LOW,'native budget')
        net=math.floor(stake*.998**2*r)-stake-6200
        must(net==e['net'],'native sale net')
        equity+=net
        counts[e['kind']]+=1
        prev=y
    must(all(audit.get(k,0)==v for k,v in counts.items()))
    must(audit['signals']==sum(audit.get(k,0) for k in ('time','stop','overlap','window_end','too_small')))

def old_score(book,label):
    cut=stamp(label)
    first=stamp(earlier(label))
    must(book['earliest']<=first and cut<=book['right'])
    reported=held=boundary=carried=total=0
    last=None
    for e in book['events']:
        if e['decision']>=cut:
            break
        x=e['observed']
        if x+H>=cut:
            held+=1
            boundary+=int(x+H==cut)
        elif x>=first:
            total+=e['net']
            reported+=1
            carried+=int(e['decision']<first)
            last=x+H
    return dict(status='idle' if not reported else 'positive' if total>0 else 'nonpositive',
                score=total,known_net=total,closed=reported,pending=held,boundary=boundary,
                earlier_opens=carried,no_entry=0,gap=None,latest_known=last)

def check_row(row,pred,tag):
    for k,v in pred.items():
        text='' if v is None else str(v)
        must(row[k]==text,f'{tag} {k}, expected {text}, received {row[k]}')

def rank_history(calendars,frozen,rows):
    choices={}
    scores=[]
    for label in MONTHS:
        phase=stage(label)
        source=phase if stamp(label)>window(phase)[0] else PHASES[PHASES.index(phase)-1]
        byrole={r:old_score(calendars[source,r],label) for r in ROLE}
        top=max(v['score'] for v in byrole.values())
        choice=0 if top<=0 else min(i for i,v in byrole.items() if v['score']==top)
        must(frozen[label]==choice,'archived choice mismatch '+label)
        choices[label]=choice
        for i,score in byrole.items():
            data=dict(group='majors',phase=phase,month=label,source_phase=source,prior_month=earlier(label),
                      role=i,chosen=int(i==choice),**score)
            check_row(rows[label,i],data,'score '+label)
            scores.append(data)
    must(len(scores)==len(rows)==192 and frozen==choices)
    return choices,scores

def select_opportunities(calendars,choices):
    # Restrict to original accepted source starts, before changing any account amount.
    index={}
    for phase in ORDER:
        for i in ROLE:
            for e in calendars[phase,i]['events']:
                t=e['decision']
                if choices[month(t)]==i:
                    must(t not in index)
                    index[t]=dict(role=i,phase=phase,**e)
    # The source can nominate a new role while the former one is still open.
    # Remove that conflict by original decision time. Omissions cannot introduce alternatives.
    accepted=[]
    last=0
    for d,e in sorted(index.items()):
        if d>last:
            accepted.append(e)
            last=e['observed']
    count=Counter(e['phase'] for e in accepted)
    must([count[k] for k in ORDER]==[66,25,21],'changed admitted starts')
    return index,accepted

def get_sources():
    reader(ROOT/'Plan.md',SCOPE)
    reader(CONTRACT,FIELDS)
    calendars={}
    controls={}
    choices={}
    scores={}
    expected={phase:{} for phase in ORDER}
    for folder,(plan,receipt,cal) in RECEIPTS.items():
        reader(folder/'Plan.md',plan)
        files=json.loads(reader(folder/'Computed.json',receipt))['files']
        raw=json.loads(reader(folder/'Calendars.json',cal))
        must(raw['plan']==plan)
        def old(name):
            return reader(folder/name,files[name])
        saved=json.loads(old('Choices.json'))
        baseline=json.loads(old('Controls.json'))
        for phase in (PHASES[:3] if folder==EARLY else PHASES[2:]):
            prefix='majors/'+phase
            terms=raw['controls'][prefix]
            a,b=window(phase)
            must((stamp(terms['left']),stamp(terms['right']))==(a,b))
            must(terms['symbol']=='SOLUSDT' and min(terms['first'],terms['last'])>0)
            must(terms['last']/terms['first']==terms['ratio'])
            must(controls.get(phase,terms)==terms)
            controls[phase]=terms
            for i in ROLE:
                book=raw['calendars'][f'{prefix}/{i:02d}']
                must(calendars.get((phase,i),book)==book,'shared phase mismatch')
                audit_source(book,phase,i)
                calendars[phase,i]=book
            if prefix in saved:
                must(not choices.keys()&saved[prefix].keys())
                choices.update(saved[prefix])
                for rate,archive in COST_MAP.items():
                    expected[phase]['sol',rate]=baseline[prefix+'/'+archive]
        for name in ('Scores','Reviews','Positions','Months'):
            for row in read_csv(old(name+'.csv')):
                if row['group']!='majors':
                    continue
                if name=='Scores':
                    k=row['month'],int(row['role'])
                    must(k not in scores)
                    scores[k]=row
                elif row['policy']=='Monthly':
                    key=(name,row['sizing'],row['cost'])
                    expected[row['phase']].setdefault(key,[]).append(row)
        for row in json.loads(old('Accounts.json')):
            if row['group']=='majors' and row['policy']=='Monthly':
                key='Account',row['sizing'],row['cost']
                expected[row['phase']][key]=row
    must(len(calendars)==48 and len(choices)==16)
    chosen,points=rank_history(calendars,choices,scores)
    index,accepted=select_opportunities(calendars,chosen)
    return dict(controls=controls,choices=chosen,scores=points,index=index,accepted=accepted,
                expected=expected,source_sales={phase:sum(len(calendars[phase,i]['events']) for i in ROLE)
                for phase in PHASES})
