"""Recheck vault navigation and board history from the project itself."""
import sys,hashlib,json,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
sys.path.insert(0,str(LAB/'ops'))
import verify_board as v
import board_io as b
import update_board as u
from verify import verify
def measure():
    verify()
    notes,bases,lookup=v.paths()
    edges={}
    hashes={}
    for p in notes+bases:
        s=v.load(p)
        name=p.stem if p.suffix=='.md'else p.name
        hashes[name]=v.digest(s.encode('utf8'))
        links=[t.split('|')[0].split('#')[0].strip().lower()for t in re.findall(r'\[\[([^\]\n]+)\]\]',s)]
        v.links(s,p,lookup)
        edges[name.lower()]=links
    seen=set()
    q=[('home',0)]
    deep={}
    while q:
        k,n=q.pop(0)
        if k in seen:continue
        seen.add(k)
        deep[k]=n
        q.extend((t,n+1)for t in edges[k])
    v.require(set(edges)==seen,'Unreachable '+str(set(edges)-seen))
    v.require(deep['december 27 run']==1 and 'december 27 run'in edges['team handoff'],'run shortcut')
    v.require('Contributions.csv' in v.load(lookup['december 27 run']),'register')
    v.require('TASKS.md' in v.load(lookup['home']),'queue')
    v.require('Pip%20Knowledge/Home.md'in v.load(v.ROOT/'TASKS.md'),'home')
    v.require(not b.PENDING.exists(),'handoff pending')
    _,used=b.historical(u.prepare)
    state={'receipts':len(used),'notes':len(notes),'bases':len(bases),'reachable':len(seen),'max_hops':max(deep.values()),
           'id_hashes':hashes,'date_paths':deep,'roster':v.digest((HERE/'Contributions.csv').read_bytes())}
    print(len(used),'receipts',len(notes),'notes',len(bases),'indexes reachable in',state['max_hops'],'steps')
    return state
if __name__=='__main__':
    v.check()
    a=measure()
    if sys.argv[1:]==['initial']:
        b.fresh(HERE/'Navigation.json',b.serialize(a))
