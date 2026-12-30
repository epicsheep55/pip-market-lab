"""Check the six-step correction, retain the old practice view and publish only over our prior page."""
import sys,os,json
from pathlib import Path
from urllib.parse import quote
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
import publish as p
OLD='6b2018f0bc2f387576b25e28844f1a143abdee67b829153ef86fcab31ff783bc'
BASE='5b33940d5592fec59665e10d37ff7891d240c77117b4c027990499dc83d1ac3d'
dest=p.OUT/'Roadmap.html'
prior=F/('Proof-'+OLD[:12]+'.json')
archive=F/('Previous-'+OLD[:12]+'.txt')
t={**p.T,'proof':F/'Eligibility.md'}
app=p.COMP.parent.parent
rules={app/'agents/strength.py':('REQUIRED = frozenset','"MIGRATION"','REQUIRED <='),
       app/'agents/market.py':('issue = migration_problem(c, ctx.now)','vote("MIGRATION", False'),
       app/'agents/proof.py':('c.dex_id != "pumpswap"','c.migration_mint != c.mint','c.migration_pool != c.pair'),
       app/'live/admission.py':('require(qualified(decision)',)}
def updated():
    original=p.check()
    assert p.h(prior)==BASE and json.loads(p.blob(prior))['page']==OLD
    assert p.sha(p.render(p.OUT))==OLD
    for file,words in rules.items():
        content=p.blob(file).decode()
        assert all(k in content for k in words)
    doc=p.data('Next.json')
    steps=doc['steps']
    assert len(steps)==6 and [s['who']for s in steps]==[s['who']for s in original['steps']]
    assert [(s.get('gone'),s.get('n'))for s in steps]==[(1,4),(0,1),(0,1),(0,100),(0,4),(None,None)]
    assert [u[0]for u in steps[0]['todo']]==['done','wait','wait','wait']
    assert not any(u[0]=='done'for s in steps[1:]for u in s['todo'])
    assert 'PumpSwap'in steps[0]['next']and 'RAY'not in steps[0]['next']and 'paper'in steps[0]['next']
    assert '10 of 12'in steps[-1]['todo'][2][2]and 'both risk'in steps[-1]['todo'][2][2]
    assert all(s['link']in t and s['next']and s['fail']for s in steps)
    return doc
def render(where):
    doc=updated()
    doc['links']={key:quote(os.path.relpath(path,where).replace('\\','/'))for key,path in t.items()}
    for path in t.values():assert p.blob(path)
    template=p.blob(F/'Template.html').decode()
    assert template.count('@@MODEL@@')==1
    return template.replace('@@MODEL@@',json.dumps(doc,ensure_ascii=False).replace('<',r'\u003c')).encode('utf8')
def run(op,args):
    assert op in ('preview','publish','verify')
    preview=render(F)
    live=render(p.OUT)
    a,b=p.sha(preview),p.sha(live)
    draft=F/('Draft-'+a[:12]+'.html')
    if op=='preview':
        assert not args
        print(p.save(draft,preview,True),b)
        return
    assert args==[a,b] and p.blob(draft)==preview
    qa=F/('QA-'+a[:12]+'-draft.json')
    audit=json.loads(p.blob(qa))
    assert audit['pin']==a and audit['reader']==p.h(F/'layout2.cjs')
    assert audit['coverage']==84 and len(set(audit['widths']))==14
    if op=='publish'and p.h(dest)==OLD:
        assert p.save(archive,p.blob(dest),True)==OLD
        temp=p.OUT/('Roadmap-'+b[:12]+'.tmp')
        assert p.save(temp,live,True)==b and p.h(dest)==OLD
        os.replace(temp,dest)
    assert p.h(archive)==OLD and p.blob(dest)==live
    if op=='verify':
        final=json.loads(p.blob(F/('QA-'+b[:12]+'-installed.json')))
        assert final=={**audit,'pin':b}
    refs=[prior,archive,qa,*rules,*t.values(),*(F/x for x in ('layout2.cjs','publish.py','revise.py','Template.html','Next.json'))]
    proof={'preview':a,'page':b,'prior':OLD,'source':{f.relative_to(p.ROOT).as_posix():p.h(f)for f in refs}}
    print(a,b,p.save(F/('Proof-'+b[:12]+'.json'),p.encode(proof),op=='publish'))
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12)and sys.flags.isolated
    run(sys.argv[1],sys.argv[2:])
