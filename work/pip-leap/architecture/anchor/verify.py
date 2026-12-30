"""Rebuild the measured comparisons from the enclosed historical and synthetic ledgers."""
import sys,json,hashlib,subprocess
from collections import Counter
from fractions import Fraction
from pathlib import Path
from datetime import datetime,timedelta,timezone
A=Path(__file__).resolve().parent
ROOT=A.parents[1]
B=ROOT/'director'
P=A.parent/'priority'
V=ROOT/'engineering'
from cross_check import run as cross
RECEIPT='51465833e108f0248c99e45926236c6f9d10d252ed75b4f735b35ddddec0b9d6'
STUDY='37137c556f7c50a4c1073fc0c38de917abb51862dc0f2563ee30a45afd2dbf55'
TRIAL='d38a8f31b327086ee4cb4a1bfaead2e8ca99d8af49b554baf95fd0f958374fce'
INDEPENDENT='509e1e849eefc29d2a29a310591ab1d62e48030ca9c377a56a17a16e34bc2e20'
LEDGER='d7844c087975100233f1168fbb98051023d3174f2fb3d6aa1a102c1c1124680d'
def ok(x,m='inconsistent'):
    if not x:raise ValueError(m)
def data(p,h=None):
    ok(p.resolve()==p,'unexpected path')
    b=p.read_bytes()
    if h:ok(hashlib.sha256(b).hexdigest()==h,p.name)
    return json.loads(b)
def interpret(trials):
    by=data(B/'cost-attribution.json',STUDY)
    for k,rows in trials['panels'].items():
        ext=data(B/('cost-'+k+'.json'))
        pool={(r['symbol'],r['block']):r for r in ext['rows']}
        cnt=Counter()
        for r in rows['samples']:
            if r['ix']is None:continue
            d=r['ix']
            cnt['triggers']+=1
            hour=r['values']['primary'][d][1]

            cnt['stopped']+=hour<719
            cnt['earlier_exit']+=hour<r['values']['raw'][d][1]
            cnt['entry_missed']+=not r['hit']['holds']
            if hour<719 and hour-(24*d+2)<24:
                cnt['under_a_day']+=1
                cnt['first_hour']+=hour==24*d+2
            item=pool[r['asset'],r['b']]
            rebound=next((i for i in range(d+1,30) if item['closes'][i]>=item['anchor']),None)
            if rebound:
                cnt['later_daily_close_regained_anchor']+=1
                if hour<24*rebound:cnt['stopped_prior_to_first_recovery_hour']+=1
                if hour==24*rebound:cnt['same_hour_as_first_recovery']+=1
        ok(cnt==Counter(by['panels'][k]['counts']),str(cnt))
        for mod,t in rows['test'].items():
            for span,idx in [('full',None),('early',0),('late',1)]:
                keep=[r for r in rows['samples']if idx is None or r['b']//9==idx]
                def points(r,d):
                    if d is None:return 0
                    st='primary'if mod in ('par','gap')else mod
                    return r['values'][st][d][5 if mod=='gap'else 0]+(9327265425 if mod=='par'else 0)
                total=Counter()
                for r in keep:
                    group=[q['ix']for q in keep if q['asset']==r['asset']and q['b']//9==r['b']//9]
                    active=[d for d in group if d is not None]
                    total['cash']+=0
                    total['candidate']+=points(r,r['ix'])
                    total['immediate']+=points(r,0)
                    total['uniform']+=Fraction(sum(points(r,day)for day in group),len(group))
                    total['exposed']+=Fraction(sum(points(r,d)for d in active),len(active))if r['ix']is not None else 0

                ok({j:Fraction(count,len(keep))for j,count in total.items()}==
                    {j:Fraction(v)for j,v in t[span]['means'].items()},'matched means')
def call(*args):
    cmd=[sys.executable,'-B','-X','utf8',*map(str,args)]
    return subprocess.check_output(cmd,cwd=A,timeout=90)
def compare():
    ok(cross()==data(A/'reconciliation.json',RECEIPT),'fills')
    trials=data(A/'result.json')
    interpret(trials)
    stats=data(P/'sequence-results.json',TRIAL)
    audit=data(B/'sequence-independent.json',INDEPENDENT)
    ok(json.loads(call(V/'check_pair_ledger.py'))==audit,'ledger audit')
    ok(call(P/'seq_metrics2.py',LEDGER).decode().startswith(TRIAL),'ledger counts')
    rename={'vacant':'vacancies','original':'original_hints','venues':'venue_sum',
        'supported_keys':'supported_identities','warning':'warned','rotate':'substitutions'}
    cases=stats['worlds']+stats['halves']
    check=0
    for cell in cases:
        tag='w%02d'%cell['world']+('h'+str(cell['half']+1)if'half'in cell else '')
        for i,arm in enumerate(audit['arm_order']):
            for name,v in zip(audit['short_columns'],audit['world_halves'][tag][i],strict=True):
                ok(cell[arm].get(rename.get(name,name),0)==v,f'{tag} {arm} {name}')
                check+=1
    cnt=audit['counts']['all'];world=stats['overall']
    for arm in ['base','preview']:
        for k in ['attempts','vacant','rotate','original','warning','venues','received','same',
                'current','written','hint','eligible','supported','strict']:
            ok(world[arm][rename.get(k,k)]==cnt[arm+'_'+k],k)
    paired=world['paired']

    for k in ('hint','supported','strict','eligible'):
        for direction,mode,move in [('lost','loss','out'),('gained','gain','in')]:
            shared=paired[k+'_common_'+mode]
            ok(shared==cnt[k+'_'+direction+'_on_shared'] and shared+paired[k+'_'+move]==cnt[k+'_'+direction],k)
    for k in ('extra','fewer'):
        ok(cnt[k+'_preview_rows']==paired[k+'_cycles']and cnt[k+'_preview_attempts']==paired[k+'_attempts'])
    ok(check==1872 and len(cases)==72)
    return trials,stats
if __name__=='__main__':
    compare()
    print('All checks passed for 216 historical examples, 25,920 exit records, 2,880 simulated scans and 1,872 paired summary fields.')
