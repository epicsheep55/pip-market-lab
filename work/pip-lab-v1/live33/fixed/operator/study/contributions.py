"""Read-only reconciliation of eleven leads, their specialists and independent critics."""
from pathlib import Path
from hashlib import sha256
import sys,json
HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
def need(val):
    if not val:raise ValueError("inconsistent delivery")
def files(p):
    return json.loads(p.read_bytes())
def digest(p):
    return sha256(p.read_bytes()).hexdigest()
def project():
    prior=files(HERE.parent/'Roster.json')
    retained={r['owner']for r in prior['records']}
    unique={r['sha256']for r in prior['records']}
    need(len(retained)==33 and len(prior['records'])==66)
    for r in prior['records']:
        need(digest(FIX/r['file'])==r['sha256'])
    entries=[]
    for lead in ["evidence50","execution","costs","robustness","ideas","routing","opportunity","validation","dataset","visual","challenge"]:
        folder=FIX/lead/'closed'
        info=files(folder/'Owners.json')
        need(len(info)==3)
        for line in info:
            role=line.get('id',line.get('owner'))
            agent='/root/'+lead+('' if role==lead else '/'+role)
            file=line.get('file') or line['files'][0]
            p=(folder/file).resolve()
            need(p.is_relative_to(folder) and p.stat().st_size>25 and agent in retained and line['task'].strip())
            entries.append(dict(agent=agent,assignment=line['task'],file=str(p.relative_to(FIX).as_posix()),sha256=digest(p)))
    need(len(entries)==33 and {r['agent']for r in entries}==retained)
    need(len({r['file']for r in entries})==len({r['sha256']for r in entries})==33)
    need(len({r['assignment']for r in entries})==33 and not unique.intersection(r['sha256']for r in entries))
    return dict(agents=33,team_leads=11,all_phases=99,previous=digest(HERE.parent/'Roster.json'),closed=entries)
if __name__=='__main__':
    out=project()
    raw=(json.dumps(out,ensure_ascii=True,indent=2,sort_keys=True)+'\n').encode('ascii')
    p=HERE/'Contributions.json'
    if sys.argv[1:]==['seal']:
        with p.open('xb')as fp:fp.write(raw)
    need(p.read_bytes()==raw)
    print('same 33 researchers, 11 teams, 33 new distinct files, 99 selected contributions',digest(p))
