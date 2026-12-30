"""Independently rerun the matched summaries, checking both attribution methods."""
import json, hashlib
from fractions import Fraction as F
from pathlib import Path

HOME=Path(__file__).resolve().parent
TEAM=HOME.parent/"teams/peer_gap_review"
H=lambda b:hashlib.sha256(b).hexdigest()
def check(b):
    if not b:raise ValueError('peer discrepancy')
def read(p,d):
    check(p==p.resolve())
    b=p.read_bytes()
    check(H(b)==d)
    return json.loads(b)
def pair(main,other):
    labels={"above","below","equal"}
    used=0
    for ours,theirs in main:
        x=ours
        check([x['count'],x['compared'],x['gaps']]==[other['coverage'][key]for key in ('starts','comparable','unknown')])
        for metric in ['gross','net']:
            own=x[metric]
            ref=other[metric][theirs]
            if own is None:
                check(ref['difference']['sum']is None and x['compared']==0)
            else:
                check(F(own['selected'])==F(other[metric]['matched_picks']['sum']))
                check(F(own['control'])==F(ref['benchmark']['sum']))
                check(F(own['gap'])==F(ref['difference']['sum']))
                check(F(own['median'])==F(ref['difference']['median']))
                check({k:own[k]for k in labels}==ref['difference']['signs'])
            used+=1
    return used
def run():
    original=read(HOME/'Results.json','ed71d46e828851112ae7492f88608187ba7f3615a6bee1e6eed165f022db144a')
    report=read(TEAM/'Report.json','c3b8af23668c04fdf139b2f090d76057a13dc038b19461a12907360ca5e5f288')
    data=read(TEAM/'Records.json','5eec76a6e5dd09d0d882c3e2d6ad707c9e6b466605c3b3ae2a0a535bfbdc95db')
    critique=read(TEAM.parent/'selection_gap_critic/Checks.json','c7e0aa85968e2dc31a988b1b82fa8e5a90bdc8fcbe1823184f582f83b182ec9e')
    check(len(data)==1255)
    used=0
    counts={}
    # The critic uses Counter and omits absent classes. Its digest above binds this representation.
    for name,ref in [('all_starts',['all','others']),('without_SOL_picks',['other_all','other_others'])]:
        z=report[name];items=[];full=[]
        for k,r in original['paths'].items():
            g,i=k.split('-')
            t=z['by_path'][g+'|'+i]
            items.append((r,t))
            if name=='all_starts':
                c=critique['by_path'][g+'/'+i+'/resolved']
                check(r['self_sol']==c.get('sol_self',0)and r['ledger']['count']==c['closed'])
                check(r['all']['compared']==c['broad_complete'])
                check(r['same_rule']['alone']==c['rule_none'] and r['same_rule']['compared']==c.get('rule_complete',0))
        for key,section in original['totals'].items():
            items.append((section,z['subsets']['all'if key=='combined'else key]))
        for row,other in items:
            used+=pair([(row[ref[0]],'including'),(row[ref[1]],'excluding')],other)
        for key in ref:
            records=[v[key]for v in original['paths'].values()if v[key]['compared']]
            whole=[a for a in records if not a['gaps']]
            stats=original['totals']['combined'][key]
            x=stats['net']
            counts[key]=dict(available=stats['compared'],missing=stats['gaps'],ahead=x['above'],behind=x['below'],equal=x['equal'],
               gap_micro_mean=float(F(x['gap'])/stats['compared']),gap_micro_median=float(F(x['median'])),
               complete=len(whole),complete_ahead=sum(F(a['net']['gap'])>0 for a in whole),
               some=len(records),available_ahead=sum(F(a['net']['gap'])>0 for a in records))
    check(used==176)
    return dict(operator=H((HOME/'Results.json').read_bytes()),replay=H((TEAM/'Report.json').read_bytes()),
           support=H((TEAM.parent/'selection_gap_critic/Checks.json').read_bytes()),method=H(Path(__file__).read_bytes()),
           compared=used,coverage=counts,checked_starts=len(data),alternative_slots=sum(len(d['alternatives'])for d in data))
if __name__=='__main__':
    p=HOME/'PeerMatch.json'
    values=run()
    b=(json.dumps(values,indent=2,sort_keys=True)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b)
    print(H(b),values['compared'],values['coverage']['all'])
