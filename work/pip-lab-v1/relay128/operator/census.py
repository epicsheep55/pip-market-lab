"""One local inventory. Distinct proofs are necessary. Only a human review can assess overlap in purpose."""
import csv, hashlib, io, itertools, json, os, re, sys
from pathlib import Path
from urllib.parse import quote
from collections import Counter

BASE=Path(__file__).resolve().parent
AREA=BASE.parent
LAB=AREA.parent
def require(cond,msg):
    if not cond: raise ValueError(msg)
def blob(path):
    require(path.is_file() and not path.is_symlink(),str(path))
    return path.read_bytes()
def digest(b):
    return hashlib.sha256(b).hexdigest()
def unique(pairs):
    obj={}
    for key,value in pairs:
        require(key not in obj, 'Duplicate JSON key '+str(key)); obj[key]=value
    return obj
def parse(p):
    return json.loads(blob(p).decode('utf-8-sig'),object_pairs_hook=unique,parse_constant=lambda x:require(False,x))
def launch():
    t=parse(BASE/'Launch.json')
    require(t['status']=='running' and t['leads']==len(t['teams'])==11 and t['workers']==117,'headcounts')
    require([r['id'] for r in t['teams']]==list(range(436,447)),'IDs')
    require(len(set(x['lead'] for x in t['teams']))==11,'Leads')
    for k in t['teams']:
        workers=k['specialists']
        require(k['lead'] not in workers and 'critic' in workers and len(workers)==len(set(workers))==(9 if k['id']<=440 else 12), k['lead'])
        require(all(re.fullmatch(r'[a-z0-9_]+',x) for x in workers+[k['lead']]),'Names')
    return t['teams']
def safe_file(base,fn):
    require(isinstance(fn,str) and not any(c in fn for c in '\n\r\0:?#<>|'),'Bad file')
    path=Path(fn)
    require(not path.is_absolute() and '..' not in path.parts and not path.drive,'Unsafe '+fn)
    target=(base/path).resolve()
    require(target.is_relative_to(base.resolve()) and target!=base and target.is_file(),str(target))
    return target
def words(t):
    return set(re.findall(r'[a-z0-9]{3,}', t.lower()))-set('the and only prior this that for then all per with its from into each one across are test check verify independent against'.split())
def build(strict=True):
    out=[]; meta=[]; missing=[]; errs=[]
    for t in launch():
        lead=t['lead']; base=AREA/lead; roster=base/'Owners.json'
        if not roster.is_file():
            missing.append(lead);continue
        try:
            names=[lead]+t['specialists']
            records=parse(roster)
            require(isinstance(records,list) and len(records)==len(names), 'Expected '+str(len(names))+' owners')
            pending=[]; paths=set()
            for r in records:
                who=r['id'].strip().rstrip('/').split('/')[-1]
                require(who in names,'Owner absent or outside assignment '+who)
                names.remove(who)
                task=' '.join(r['task'].split())
                require(len(task)>=5, 'Task too short')
                p=safe_file(base,r['file'])
                relative=p.relative_to(base.resolve())
                require(relative.as_posix()!='Owners.json' and relative not in paths,'Owner file shared or circular')
                paths.add(relative)
                data=blob(p);require(len(data.strip())>=20,'Proof missing '+str(relative))
                pending.append(dict(team=t['id'],owner=lead if who==lead else lead+'/'+who,
                                    role='Lead' if who==lead else 'Critic' if who=='critic' else 'Specialist',
                                    task=task,file=lead+'/'+relative.as_posix(),bytes=len(data),sha256=digest(data)))
            require(not names,'Missing '+str(names))
            out.extend(sorted(pending,key=lambda r:r['owner']))
            bindings={}
            for f in ['Review.md','Owners.json','Result.json','verify.py']:
                if not (base/f).is_file():missing.append(lead+'/'+f); continue
                data=blob(safe_file(base,f));require(data.strip(),lead+'/'+f)
                if f.endswith('.json'):parse(base/f)
                bindings[f]=digest(data)
            meta.append(dict(id=t['id'],lead=lead,hashes=bindings))
        except Exception as err:errs.append(lead+' '+str(err)[:160])
    for key in ('owner','file','sha256','task'):
        counts=Counter(str(r[key]).strip().casefold() for r in out)
        for val,n in counts.items():
            if n>1:errs.append('Duplicate '+key+' among '+','.join(r['owner'] for r in out if str(r[key]).strip().casefold()==val))
    if strict:
        require(not missing and not errs and len(out)==128 and len(meta)==11, f'{len(out)} available. Missing {missing}. Errors {errs}')
    nearby=[]
    for a,b in itertools.combinations(out,2):
        x,y=words(a['task']),words(b['task'])
        if not x or not y:continue
        k=len(x&y)/len(x|y)
        nearby.append((round(k,3),a['owner'],b['owner']))
    return dict(missing=missing,errors=errs,teams=meta,owners=out,closest=sorted(nearby,reverse=True)[:20])
def files():
    data=build()
    f=io.StringIO(); w=csv.DictWriter(f,fieldnames=list(data['owners'][0]),lineterminator='\n')
    w.writeheader();w.writerows(data['owners'])
    md=['# One roadmap and eleven teams', '', 'At 02:01 UTC on 30 December 2026 the [launch snapshot](Launch.json) showed all 128 agents active together. The table lists delivered work. It does not show who is running now. A critic challenges one conclusion in each team. Only Evidence manages the sequence.', '', '[Results](Report.md) · [Download the inventory](Contributors.csv) · [Team boundaries](../Brief.md)', '']
    for t in data['teams']:
        lead=t['lead']
        md.extend(['## '+str(t['id'])+' · '+('Evidence' if lead=='evidence50' else lead.title()),'', '[Team findings](../'+lead+'/Review.md) · [Reproduction check](../'+lead+'/verify.py)', '', '| Owner | Assignment | Proof |','|---|---|---|'])
        for line in data['owners']:
            if line['team']!=t['id']:continue
            who=line['owner'].split('/')[-1].replace('_',' ')
            title=who.title() if line['role']!='Lead' else 'Team lead'
            desc=line['task'].replace('|','\\|').replace('<','&lt;').replace('>','&gt;').replace('[','\\[')
            md.append('| '+title+' | '+desc+' | [View](../'+quote(line['file'])+') |')
        md.append('')
    return {'Contributors.csv':f.getvalue(),'Teams.md':'\n'.join(md),'Inventory.json':json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True)+'\n'}
def run():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'Use Python 3.12 -B -I -S')
    mode=sys.argv[1:] or ['verify']
    if mode==['status']:
        d=build(False);print(len(d['owners']), 'contributions with evidence', [t['lead'] for t in d['teams']]);print(d['missing'],d['errors']);print(d['closest'][:6]);return
    require(mode in (['write'],['verify']),'unknown mode')
    content=files()
    if mode==['write']:
        require(not any((BASE/f).exists() for f in content),'Existing inventory')
        for f,s in content.items():
            with (BASE/f).open('xb') as dest:dest.write(s.encode('utf8'))
    for f,s in content.items():require(blob(BASE/f)==s.encode('utf8'),'Inventory changed '+f)
    print('11 leads, 11 critics and 106 other specialists. 128 different assignments and proof files. 11 team packages bound.')
if __name__=='__main__':run()
