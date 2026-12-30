"""Exploratory routing evidence. Only cross-checked market voter aggregates leave this module."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from decimal import Decimal
from pathlib import Path
import re,sys,json,hashlib
HOME=Path(__file__).resolve().parent
sys.path.insert(0,str(HOME.parent/'vetoes'))
import audit as v
from audit import need,ref,RUG,MACRO,RESEARCH,WALLET
VETO='b0149a309c26f41a2c7f7b3373d2ae7254127236e09991c92f525f4a77aaa099'
EARLY={'Quote skipped after a failed safety check':'safety',
       'Quote skipped · no verified recent independent sale':'sale',
       'Quote skipped · account is unavailable or full':'account'}
EARLY.update({x:'chart' if 'Sniper' in x else 'alignment'for x in v.DEFER})
UNSUPPORTED={'missing or unsupported route','unsupported intermediate asset','unsupported route split',
   'unsupported SOL bridge','unsupported or inconsistent route preview','unsupported venue or quote asset'}
MISSING={'no public Jupiter quote (HTTP 400)','quote timed out','malformed quote','missing price impact',
   'HTTP 404','HTTP 429','HTTP 500','HTTP 503','HTTP 502','HTTP 504','invalid price impact'}
IMPACT=re.compile(r'(?:Jupiter estimate · )?Impact ([0-9]{1,3}(?:\.[0-9]{1,40})?)% exceeds the 1% cap( on entry · exit quote skipped| on exit)?')
LIQ='LIQUIDITY_WARDEN'

def label(c):
    status=c.quote_status
    if not isinstance(status,str)or not 0<len(status)<300:return 'unknown'
    if c.quote_full is True:return 'complete' if status=='verified'else 'conflict'
    if status=='verified':return 'conflict'
    if status in EARLY:return 'skip_'+EARLY[status]
    head=''
    for t in ('entry','exit'):
        if status.startswith(t+' '):
            head=t
            status=status[len(t)+1:]
            break
    side=head or 'unspecified'
    if status in UNSUPPORTED:return 'unsupported_'+side
    if status in MISSING:return 'incomplete_'+side
    m=IMPACT.fullmatch(status)
    if m:
        impact=Decimal(m[1])
        if not Decimal(1)<impact<=Decimal(100):return 'conflict'
        tip=('entry' if m[2].startswith(' on entry') else 'exit') if m[2] else ''
        if head and tip and head!=tip:return 'conflict'
        return 'impact_'+(tip or side)
    return 'unknown'

def ceiling(yes,liquidity):
    need(set(yes)<=set(RESEARCH)and len(yes)==len(set(yes)),'roles')
    return len(set(yes)|WALLET|{MACRO}|({LIQ}if liquidity else set()))

def compute(rows,reasons):
    k=defaultdict(lambda:defaultdict(v.Counts))
    for row in rows:
        coin=row.coin
        mint=coin.mint
        r=reasons[row.cycle,mint]
        y=set(row.signals)
        macro='yes' if MACRO in y else v.macro(coin,row.at,r[MACRO],r['amount'])
        kind=label(coin)
        def add(g,a,b):k[g][a].add(b,mint)
        def mark(a,b):add('counts',a,b)
        for key in ('all',kind):
            mark(key,'reviews')
            add('macro',key,macro)
            if MACRO in y:mark(key,'risk_gate')
            if RUG in y:mark(key,'rug')
            if {RUG,MACRO}<=y:mark(key,'both')
            if {'WHALE_TRACKER','VOLUME_ANALYST'}<=y:mark(key,'pair')
            for mode in (False,True):
                count=ceiling(y,mode)
                token='both'if mode else 'risk'
                if key=='all':add('ceiling',token,str(count))
                if count>=10:
                    mark(key,token+'_total')
                    if RUG in y:mark(key,token+'_allowed')
    return {g:{x:a.save()for x,a in sorted(y.items())} for g,y in sorted(k.items())}

def sample(start,end):
    why={}
    def stream():
        for rec in ref.source():
            if (type(rec)is dict and rec.get('reference_only')is True and v.number(rec.get('at'))
                and start<=rec['at']<end and type(rec.get('cycle'))is int and type(rec.get('mint'))is str
                and type(rec.get('votes'))is list and rec.get('mode')=='live' and rec.get('source')=='live'
                and rec.get('event')in ('skip','approval') and type(ref.validate_row(rec))is ref.Row):
                key=rec['cycle'],rec['mint']
                why[key]={w['agent']:w['reason']for w in rec['votes']if w['agent']in (RUG,MACRO)}
                why[key]['amount']=rec.get('amount')
            yield rec
    rows,miss=ref.selection(stream(),start,end)
    return rows,miss,why

def n(table,key):return table.get(key,{}).get('checks',0)
def reconcile(result,previous):
    total=v.check_counts(previous)
    rows=result['counts'];cross=result['macro']
    need(set(rows)==set(cross) and n(rows['all'],'reviews')==total,'cohort')
    keys=set(rows)-{'all'}
    for group in [rows,cross]:
        allkeys=set(group['all'])
        for key in keys:need(set(group[key])<=allkeys,'column')
        for field in allkeys:
            need(sum(n(group[z],field)for z in keys)==n(group['all'],field),'row-sum')
        for key,col in group.items():
            for point in col.values():need(0<point['mints']<=point['checks']<=n(rows[key],'reviews'),'bounds')
    need(rows['all']['reviews']==previous['base']['reviews'],'assets')
    for k,record in previous['macro'].items():need(cross['all'][k]==record,'risk cause')
    for label,stat in (('rug','RUG_GUARD'),('risk_gate','MACRO_CHIEF')):
        need(n(rows['all'],label)==n(previous['roles'],stat),'risks')
    for key,line in rows.items():
        need(sum(e['checks']for e in cross[key].values())==n(line,'reviews'),'cross row')
        for token in ('risk','both'):
            need(n(line,token+'_allowed')<=min(n(line,'rug'),n(line,token+'_total')),'rug approval')
    for token in ['risk','both']:
        hist=result['ceiling'][token]
        need(sum(q['checks']for q in hist.values())==total and all(4<=int(z)<=12 for z in hist),'hist')
        need(n(rows['all'],token+'_total')==sum(q['checks']for z,q in hist.items() if int(z)>=10),'ceiling')
    return total

FILES=('Protocol.md','review.py','test_review.py')
def design():
    return {k:v.digest(HOME/k)for k in FILES}
def summary(label,pin):
    lock=HOME/'Rules.json'
    need(v.digest(lock)==pin,'changed design')
    data=json.loads(v.read(lock))
    start,end,source,checks=v.ready_for(label,VETO)
    need(data['files']==design() and data['locked']<v.verify()['study'][1][1],'seal')
    prior=v.ROOT/('saved-'+label+'.json')
    before=json.loads(v.read(prior))
    need(before['code']==VETO and before['verified']==v.PLAN and before['window_sha']==v.digest(source),'veto proof')
    rows,issues,reasons=sample(start,end)
    omit=lambda z:{k:r for k,r in z.items()if k!='file_issues'}
    need(omit(issues)==omit(checks['issues']),'selection')
    need(v.encode(checks['stats'])==v.encode(ref.countrows(rows,start,end)),'warmup match')
    need(v.encode(before['counts'])==v.encode(v.breakdown(rows,reasons)),'source match')
    result=compute(rows,reasons)
    total=reconcile(result,before['counts'])
    out=dict(block=label,seal=pin,veto=v.digest(prior),zone=[start,end],total=total,groups=result)
    f=HOME/('period-'+label+'.json')
    need(f.resolve()==f,"public destination")
    if f.exists():need(v.read(f)==v.encode(out),'altered result')
    else:
        with f.open('xb')as fh:fh.write(v.encode(out))
    print(label,total,v.digest(f))
    print({k:n(a,'reviews')for k,a in result['counts'].items()})
    print(result['counts']['all'],result['ceiling'])

if __name__=='__main__':
    block,pin=sys.argv[1:]
    need(block in ('a','b'),'period')
    summary(block,pin)
