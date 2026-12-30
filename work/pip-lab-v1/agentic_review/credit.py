"""Index evidence produced by the requested teams, independently of runtime counts."""
from pathlib import Path
import json,hashlib,sys
ROOT=Path(__file__).resolve().parent
LAB=ROOT.parent
def check(x):
    if not x:raise ValueError('Missing reviewed output')
def content(p):
    check(p.is_file()and p.resolve()==p and p.is_relative_to(LAB))
    v=p.read_bytes()
    check(len(v)>115)
    return {'path':p.relative_to(LAB).as_posix(),'sha256':hashlib.sha256(v).hexdigest()}
def group(n,folder,members):
    found=[]
    for m in ['']+members:
        loc=LAB/'teams'/folder/m
        p=next((loc/f for f in ('README.md','Review.md','Report.md') if (loc/f).is_file()),None)
        check(p is not None)
        found.append(dict(owner=folder+('/'+m if m else''),**content(p)))
    return dict(task=n,contributions=found)
def build():
    z=json.loads((ROOT/'Assignments.json').read_bytes())
    base=[group(q['task'],q['lead'],q['contributors'])for q in z['teams']]
    alt=[group('PIP-'+str(168+i),'creative_'+k,v)for i,(k,v)in enumerate({
          'protect':['critic','reproduction','timing'],'switch':['counterexample','second_reader','tape_check'],
          'friction':['challenge','crosscheck'],'shelter':['challenge','independent','source_audit'],
          'opportunity':['critic','verify']}.items())]
    challenge=[group('PIP-173','places_verifier',[]),group('PIP-174','places_control',['critic'])]
    def count(g):return len(set(n['path']for obj in g for n in obj['contributions']))
    check([count(g)for g in [base,alt,challenge]]==[20,18,3])
    return dict(scope='Distinct submitted roles with reports. Includes leads. Reused owners are not added for follow-up studies. File attribution is not proof of live concurrency, unique people or ballot count.',
       requested=base,creative=alt,separate_reproduction_and_controls=challenge,
       followups=[content(LAB/'teams'/f/'README.md')for f in ['bee_peaks','bee_selection','execution20/bee_exit','creative_resize']])
if __name__=='__main__':
    b=(json.dumps(build(),indent=2,sort_keys=True)+'\n').encode()
    p=ROOT/'Contributions.json'
    if sys.argv[1]=='write':
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b)
    print(hashlib.sha256(b).hexdigest())
