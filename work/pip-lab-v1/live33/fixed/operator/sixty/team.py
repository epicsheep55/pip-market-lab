"""Verify the five selected contributions from each of the 33 returning researchers."""
import json,hashlib,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
OP=HERE.parent
FIX=OP.parent
TEAMS=["evidence50/sixty","execution/sixty","costs/sixty","robustness/sixty","ideas/sixty","routing/sixty","opportunity/sixty","validation/sixty","dataset/sixty","visual/sixty","challenge/sixty"]
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def need(ok):
    if not ok:raise ValueError("selection did not reconcile")
def selected():
    third=read(OP/'study/Contributions.json')
    prior=read(OP/'Roster.json')['records']+third['closed']+read(OP/'native/Team.json')['records']
    for r in prior:need(h(FIX/r['file'])==r['sha256'])
    ids={r.get('agent',r.get('owner')) for r in prior}
    items=[]
    for team in TEAMS:
        lead=team.split('/')[0]
        folder=FIX/team
        members=read(folder/'Owners.json')
        need(len(members)==3)
        for line in members:
            owner=line.get('id',line.get('owner'))
            identity='/root/'+lead+('' if owner==lead else '/'+owner)
            p=(folder/(line.get('file') or line.get('reader') or line['files'][0])).resolve()
            need(p.is_file() and p.stat().st_size>25 and p.is_relative_to(folder))
            items.append(dict(agent=identity,file=p.relative_to(FIX).as_posix(),task=line['task'],sha256=h(p)))
    need(len(ids)==33 and {r['agent']for r in items}==ids)
    need(len({x['task'] for x in items})==33 and len({x['file']for x in prior+items})==165)
    need(len({x['sha256'] for x in items})==33 and not {x['sha256']for x in items}.intersection(x['sha256']for x in prior))
    return dict(teams=11,agents=33,deliveries=165,prior=h(OP/'native/Team.json'),records=items)
if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    need(all((FIX/t/'verify.py').exists()for t in TEAMS))
    raw=(json.dumps(selected(),sort_keys=True,indent=2)+'\n').encode('ascii')
    dest=HERE/'Team.json'
    if sys.argv[1:]==['seal']:
        with dest.open('xb') as fp:fp.write(raw)
    need(dest.read_bytes()==raw)
    print('PASS 33 owners, 165 selected deliverables, five rounds of work, no live staffing claim',h(dest))
