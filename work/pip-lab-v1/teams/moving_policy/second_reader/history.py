"""Sealed earlier paper histories only. No external data or mutable prior code."""
from collections import Counter
import csv
from datetime import datetime, UTC
import hashlib
import io
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TEAMS = HERE.parents[1]
PINNED = {'growing_book':'4af28dae7e7ad6082e0b84c80b9c5eef2b299c1bd26289fb8c8e47e5f76a87e5',
          'later_growth':'6786643318681397b06768c60a385192fefd666099e9bdd606c529da6883bcc8'}
SCHEMA = 'f015218a97f1b1bcad93be0af1129c146b7dfcaab8823a70d812da4bcdb1eb9f'
LEAD_PLAN = '8219b0aad9e87e770e1593aa481a412931bfed625d971b9779be3527f7381291'
H = 3600
PHASES = ('explore','validation','later','extension')
ROLES = tuple(range(1,13))
FEES = {'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}


def start(s):
    return int(datetime.fromisoformat(s+'-01').replace(tzinfo=UTC).timestamp())


def label(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')


EDGES = tuple(map(start,('2024-08','2025-08','2026-02','2026-08','2026-12')))
MONTHS = tuple(sorted({label(t) for t in range(EDGES[1],EDGES[-1],24*H)}))


def check(test, msg):
    if not test:
        raise ValueError(msg)


def runtime():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
          sys.dont_write_bytecode,'Python 3.12 -B -I -S required')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def render(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(',',':'), allow_nan=False)+chr(10)).encode()


def read(path,sha):
    check(path.resolve()==path and not path.is_symlink(),'unexpected path '+path.name)
    check(isinstance(sha,str) and len(sha)==64 and all(c in '0123456789abcdef' for c in sha),'digest format')
    raw=path.read_bytes()
    check(digest(raw)==sha,'failed digest '+path.name)
    return raw


def write(name, obj):
    p=HERE/name
    check(p.parent==HERE and p.resolve()==p,'bad evidence name')
    data=render(obj)
    if not p.exists():
        with p.open('xb') as output:
            output.write(data)
    checksum=digest(data)
    check(read(p,checksum)==data,'conflicting output '+name)
    return checksum


class Seal:
    def __init__(self,folder):
        self.folder=TEAMS/folder
        self.header=json.loads(read(self.folder/'Receipt.json',PINNED[folder]))
        self.files=self.header['files']
        self.opened={}
        proof=self.obj('second_reader/Match.json')
        check(proof['lead']==self.header['computed']==self.files['Computed.json'],'lead evidence')
        check(proof.get('calendar',proof.get('lead_calendar'))==self.files['Calendars.json'],'market evidence')
        record=self.obj('second_reader/Reconstruction.json')
        if folder=='later_growth':
            locked=self.obj('second_reader/Independent.json')
            check(proof['independent']==self.files['second_reader/Independent.json'],'reader result')
            check(locked['freeze']==proof['freeze']==self.files['second_reader/Freeze.json'],'reader lock')
            check(locked['manifest']==proof['manifest']==self.header['archive'],'previously approved archive')
            check(locked['reconstruction']==self.files['second_reader/Reconstruction.json'],'independent history')
            check(locked['calendars']==self.files['second_reader/RoleCalendars.json'],'independent calendars')
            self.books={'extension':record}
            self.final_sol=locked['last_sol']
        else:
            check(proof['independent']==self.files['second_reader/Reconstruction.json'],'old reader result')
            self.books=record['majors']
        self.choices=self.obj('Choices.json')
        self.controls=self.obj('Controls.json')
        self.calendars=self.obj('Calendars.json')
        if folder=='later_growth':
            check(self.calendars['calendars']==self.obj('second_reader/RoleCalendars.json'),'extension calendars')
        self.scores={}
        for r in self.rows('Scores.csv'):
            if r['group']=='majors':
                key=(r['month'],int(r['role']))
                check(key not in self.scores,'duplicate prior score')
                self.scores[key]=r
        self.sales={}
        self.positions={}
        for r in self.rows('Positions.csv'):
            if r['group']=='majors' and r['policy']=='Monthly':
                t=int(r['decision'])
                key=r['sizing'],r['cost'],t
                check(key not in self.sales,'duplicate prior position')
                self.sales[key]=r
                if key[:2]==('Growth','standard'):
                    self.positions[t]=r
        self.months={}
        for r in self.rows('Months.csv'):
            if r['group']=='majors' and r['policy']=='Monthly':
                key=r['sizing'],r['cost'],r['month']
                check(key not in self.months,'duplicate prior month')
                self.months[key]=r
        self.reviews={}
        for r in self.rows('Reviews.csv'):
            if [r[k] for k in ('group','policy','sizing','cost')]==['majors','Monthly','Growth','standard']:
                t=int(r['decision'])
                check(t not in self.reviews,'duplicate prior review')
                self.reviews[t]=r

    def binary(self,name):
        self.opened[name]=self.files[name]
        return read(self.folder/name,self.files[name])

    def obj(self,name):
        return json.loads(self.binary(name))

    def rows(self,name):
        return csv.DictReader(io.StringIO(self.binary(name).decode('utf-8-sig')))


def native(folder):
    result={}
    for k,clock in folder.calendars['calendars'].items():
        group,phase,r=k.split('/')
        if group!='majors':
            continue
        role=int(r)
        i=PHASES.index(phase)
        a,b=EDGES[i:i+2]
        check(clock['earliest']==a and clock['right']==b and role==clock['role'],'native period')
        audit=clock['audit']
        check(audit['reviews']==(b-a)//(6*H) and not audit['unreviewed'],'native coverage')
        settled,busy=8_000_000,a-H
        for v in clock['events']:
            d,entered,last=(v[k] for k in ('decision','entry','observed'))
            end=entered+clock['duration']*H
            check(busy<d and d%(6*H)==0 and entered==d+H and entered<=last<=end<b,'dated availability')
            check((last==end and v['kind']=='time') or (last<end and v['kind']=='stop' and v['ratio']<=.85),
                  'unpriced or invalid termination')
            check(0<v['ratio']<math.inf,'invalid ratio')
            size=10_000*min(62,(min(settled//10,820_000)-6200)//10_000)
            check(size>=420_000 and size==v['native'],'paper role size')
            net=math.floor(size*(.998**2)*v['ratio'])-6200-size
            check(net==v['net'],'paper role credit')
            settled+=net
            busy=last
        counts=Counter(v['kind'] for v in clock['events'])
        check(all(audit.get(k,0)==counts[k] for k in ('time','stop')),'counts')
        result[phase,role]=clock
    return result


def score(phase,m,records,original):
    a=start(m)
    prev=label(a-1)
    prior=PHASES[PHASES.index(phase)-1] if EDGES[PHASES.index(phase)]==a else phase
    old=original.books[phase]['choices'][m]
    check(old['source']==prior and old['prior']==prev,'score month')
    evidence={}
    for r in ROLES:
        past=[v for v in records[prior,r]['events'] if v['decision']<a]
        mature=[v for v in past if v['observed']+H<a and label(v['observed'])==prev]
        unready=[v['decision'] for v in past if v['observed']+H>=a]
        boundary=[v['decision'] for v in past if v['observed']+H==a]
        stamps=[v['observed'] for v in mature]
        total=sum(v['net'] for v in mature)
        q=dict(net=total,count=len(mature),first=min(stamps,default=None),latest=max(stamps,default=None),
               from_earlier=sum(v['decision']<start(prev) for v in mature),pending=unready,
               excluded=False,gaps=[],boundary=boundary,canceled=[],settlements=[v['decision'] for v in mature])
        check(q==old['scores'][str(r)],('earlier score mismatch',m,r))
        sheet=original.scores[m,r]
        check(sheet['source_phase']==prior and sheet['prior_month']==prev and int(sheet['score'])==total
              and int(sheet['closed'])==q['count'] and not sheet['gap'],'score source')
        evidence[r]=q
    wins=[(v['net'],-r) for r,v in evidence.items() if v['net']>0]
    pick=-max(wins)[1] if wins else 0
    check(pick==(old['monthly'] or 0)==original.choices['majors/'+phase][m],'selection')
    check(all(int(original.scores[m,r]['chosen'])==(r==pick) for r in ROLES),'selected row')
    return dict(phase=phase, source=prior, previous=prev, role=pick, scores=evidence)


def read_clock():
    read(TEAMS/'moving_size/Schema.md',SCHEMA)
    read(HERE.parent/'Plan.md',LEAD_PLAN)
    old=Seal('growing_book')
    later=Seal('later_growth')
    records=native(old)
    extra=native(later)
    shared=records.keys() & extra.keys()
    check(len(shared)==12 and all(records[k]==extra[k] for k in shared),'prior July calendars')
    records.update(extra)
    check(len(records)==48 and len(MONTHS)==16,'coverage')
    events=[]; choices={}; periods={}
    for i,phase in enumerate(PHASES[1:],1):
        file=later if phase=='extension' else old
        earlier=file.books[phase]
        a,b=EDGES[i:i+2]
        check((a,b)==(earlier['first'],earlier['exclusive']),'independent boundaries')
        labels=[m for m in MONTHS if a<=start(m)<b]
        for month in labels:
            choices[month]=score(phase,month,records,file)
        start_count=len(events)
        current={v['decision']:dict(v,role=r,phase=phase)
                 for r in ROLES for v in records[phase,r]['events']
                 if choices[label(v['decision'])]['role']==r}
        activity=Counter()
        last=a-H
        for t in range(a,b,6*H):
            r=choices[label(t)]['role']
            receipt=file.reviews[t]
            check(receipt['phase']==phase and int(receipt['role'])==r and int(receipt['source_unavailable'])==0,
                  'review timing')
            check((t in current)==bool(int(receipt['scheduled'])),'schedule grid')
            activity[receipt['action']]+=1
            if t not in current:
                expected='cash' if r==0 else ('occupied' if t<=last else 'no_start')
                check(receipt['action']==expected,'unexplained prior action')
                check(receipt['held_role']==(str(events[-1]['role']) if t<=last else ''),'held role')
                continue
            if t<=last:
                check(receipt['action']=='overlap','original overlap')
                continue
            item=current[t]
            row=file.positions[t]
            check(receipt['action']=='bought' and row['phase']==phase and int(row['role'])==r
                  and item['symbol']==row['symbol'] and item['entry']==int(row['entry'])
                  and item['observed']==int(row['observed']) and item['kind']==row['kind']
                  and item['ratio'].hex()==float(row['ratio']).hex(),'original purchase')
            last=item['observed']
            events.append(item)
        part=events[start_count:]
        check(len(part)==(66,25,21)[i-1]==len(current),'original order counts')
        for rate in ('standard','lower','stress'):
            for sizing in ('Growth','Flat'):
                source=earlier[rate]['scenarios']['Monthly'][sizing]['opportunities']
                for v,row in zip(part,source,strict=True):
                    check(row['action']=='closed' and all(v[k]==row[k] for k in ('decision','entry','role','symbol','ratio'))
                          and v['observed']==row['final'] and v['kind']==row['event'],'independent original holding')
        stage='majors/'+phase
        sols=[file.controls[stage+'/'+k] for k in ('standard','stress','lower')]
        for item in sols:
            check(item['symbol']=='SOLUSDT' and item['entry']==a+H and item['exit']==b-H
                  and item['entry_price']==sols[0]['entry_price']>0 and item['exit_price']==sols[0]['exit_price']>0,
                  'SOL observation')
        market=file.calendars['controls'][stage]
        check(market['first']==sols[0]['entry_price'] and market['last']==sols[0]['exit_price'],'SOL price evidence')
        periods[phase]=dict(first=a,right=b,orders=len(part),first_sol=market['first'],last_sol=market['last'],
                           actions=dict(activity),grid=sum(activity.values()),
                           terminal_denials_all_roles=sum(records[phase,r]['audit'].get('window_end',0) for r in ROLES))
    check(later.final_sol==periods['extension']['last_sol'],'SOL final')
    check(all(v['observed']<w['decision'] for v,w in zip(events,events[1:])),'shared account order')
    check(len(events)==len(old.positions)+len(later.positions)==112,'original total')
    check(len(old.reviews)+len(later.reviews)==sum(v['grid'] for v in periods.values())==1948,'review count')
    check(len(old.scores)+len(later.scores)==192,'role-month count')
    provenance={obj.folder.name:obj.opened for obj in (old,later)}
    schedule=dict(periods=periods,choices=choices,events=events,prices=[periods['validation']['first_sol'],
                  periods['later']['last_sol'],periods['extension']['last_sol']],labels=old.calendars['labels'])
    prior=dict(books={**old.books,**later.books},sales={**old.sales,**later.sales},
               months={**old.months,**later.months})
    check(len(prior['sales'])==672 and len(prior['months'])==96,'old Monthly evidence totals')
    return schedule,prior,provenance
