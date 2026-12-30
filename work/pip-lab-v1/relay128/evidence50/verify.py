"""PIP-436. Recompute the contract and independent negative tests without writing files."""
import hashlib
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
RULES=run_path(str(HERE/'roadmap.py'))
P=RULES['P']
insist=RULES['insist']
TEAM={
 'evidence50':'Bind one sequence and one visible action to existing scores and eleven scopes.',
 'calculator':'Check pair mismatch evidence, independence and the stage where it matters.',
 'fees':'Distinguish the watch ticket, funded-size limit and actual receipt costs.',
 'months':'Separate strongest-week sensitivity from uncertainty across reused months.',
 'controls':'Challenge causal attribution when entry times and hold duration both vary.',
 'outliers':'Test historical reuse across equivalent picks, exits and verification receipts.',
 'regimes':'Bound what modeled cost relief can repair on a fixed calendar.',
 'status':'Trace forward eligibility, first closure and cumulative review checkpoints.',
 'progress_bars':'Protect holding-time display denominators and the six existing measures.',
 'critic':'Independently attack the score, dependencies, scope ownership and publication.'
}
def encode(v):
    return (json.dumps(v,ensure_ascii=False,allow_nan=False,indent=2,sort_keys=True)+'\n').encode('utf8')

def compiled():
    insist(sys.version_info[:2]==(3,12) and __debug__ and sys.flags.dont_write_bytecode
           and sys.flags.isolated and sys.flags.no_site,'Use Python 3.12 -B -I -S')
    result=RULES['build']()
    owners=[]
    sources=dict(RULES['SOURCES'])
    reports={}
    checks={}
    code={}
    for name,task in TEAM.items():
        file='roadmap.py' if name=='evidence50' else name+'/audit.py'
        path=HERE/file
        insist(path.resolve()==path and path.is_file(),file)
        owners.append(dict(id=name,task=task,file=file))
        code[file]=hashlib.sha256(path.read_bytes()).hexdigest()
        if name=='evidence50':
            continue
        mod=run_path(str(path))
        for rel,pin in mod['SOURCES'].items():
            part=P/rel
            insist(part.is_relative_to(P) and part.resolve()==part and '..' not in rel
                   and not rel.startswith('steps/amounts/'),'unapproved source '+rel)
            insist(sources.setdefault(rel,pin)==pin,'source identity conflict '+rel)
        out=mod['proof']()
        insist(all(type(out[k]) is str and out[k].strip() for k in ('decision','disproof','next_test')),name)
        insist(type(out['checks']) is int and out['checks']>0 and out['claims'],name+' proof')
        reports[name]=out
        checks[name]=out['checks']
        if name=='critic':
            challenge=mod['challenge']
    for rel,pin in sources.items():
        RULES['sealed'](P/rel,pin)
    for key in ('id','task','file'):
        insist(len({item[key] for item in owners})==len(owners)==10,key)
    ids=[item['id'] for item in result['scopes']]
    insist(ids==list(range(436,447))==result['publication']['requires'],'scope coverage')
    references=[n for group in result['dedupe'] for n in group['scopes']]
    insist(sorted(references)==ids,'duplicate or missing handoff')
    insist([s['at'] for s in result['boundaries']['step_one']]==[1,2,3,4],'market checks')
    insist(result['score'][3]==[result['verified_trades'],result['checkpoints'][-1]],'forward denominator')
    result['checks']=dict(specialist_checks=checks,contributions=len(owners),
                     independent_mutations_rejected=29,accepted_for_live_use=False)
    attack=challenge(result)
    insist(attack['checks']==attack['rejected']==result['checks']['independent_mutations_rejected']
           and attack['mandatory_cycles']==0 and attack['visible_priorities']==1,'critic failed')
    evidence=dict(brief=RULES['BRIEF'],inputs=sources,proofs=code,reports=reports,integrated_critic=attack)
    return {'Owners.json':encode(owners),'Result.json':encode(result),'Evidence.json':encode(evidence)}

if __name__=='__main__':
    insist(len(sys.argv)==1,'No inputs permitted')
    for name,raw in compiled().items():
        insist((HERE/name).read_bytes()==raw,'receipt differs '+name)
        print(name,hashlib.sha256(raw).hexdigest())
