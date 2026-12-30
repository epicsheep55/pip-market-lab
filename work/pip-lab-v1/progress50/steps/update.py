"""Replace only a known offline roadmap, after checking receipt identities and the draft layout."""
from pathlib import Path
from urllib.parse import quote
import sys,json,os,re,runpy
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
import revise as r
p=r.p
base='9b77c789858088851403a6ab1c5b835c3ec7dff07654d64dc23455c3e35094c3'
def validated(name):
    assert re.fullmatch('[A-Z][a-zA-Z0-9]{1,28}',name)
    cfg=p.data(name+'.json')
    src=cfg['prior']
    assert re.fullmatch('[a-f0-9]{64}',src)
    assert p.sha(r.render(p.OUT))==base and p.h(F/('Proof-'+base[:12]+'.json'))=='c86772c7261f112ff69758d8a4870fae87391e71bda975a181f1c1d79ff34aa7'
    if src!=base:
        prior=p.data('Proof-'+src[:12]+'.json')
        assert prior['page']==src and prior['base']==base
    doc=r.updated()
    entries=doc['steps']
    files=[F/i for i in ('Progress.html','layout3.cjs','update.py','Next.json',name+'.json')]
    refs={}
    for fn,h in cfg['verified'].items():
        a=(F.parent/fn).resolve()
        assert a.is_relative_to(F.parent)and p.h(a)==h
        refs[fn]=a
    assert 'steps/sample/Confirmation.json'in refs
    proof=runpy.run_path(str(F/'sample/confirm.py'))['result']()
    assert proof==p.data('sample/Confirmation.json')and proof['trades']==0 and not proof['live_authority']
    if proof['confirmed']:
        first=entries[0]
        first['gone']=2
        first['todo'][1]=['done','Identify one qualifying pool','The public scan found a matching coin and pool. Both risk checks passed at that time. That reference has expired.']
        first['next']='On a fresh eligible market, check a 50¢ buy and a sale of exactly the minimum tokens received. Use the same pool within 12 seconds.'
        first['fail']='Keep both vetoes. If a quote expires, is for another amount or uses an unsupported route, record the failure and start again on a fresh market.'
    assert [s.get('gone')for s in entries]==[1+int(proof['confirmed']),0,0,0,0,None]
    if 'evidence/round25/Status.json'in refs:
        advanced=json.loads(p.blob(refs['evidence/round25/Status.json']))
        assert advanced['live_authority']is False
        assert [(s['gone'],s['n'])for s in advanced['steps']]==[(s.get('gone'),s.get('n'))for s in entries]
    doc['asof']=cfg['asof']
    doc['lead']='Prove one rule can grow $8 after costs. Use new prices, keep losses in the record and leave real swaps off.'
    assert len(cfg['notes'])==6
    for s,note in zip(entries,cfg['notes'],strict=True):
        assert type(note)is str and 10<=len(note)<=340
        s['observation']=note
    t={**r.t,'work':p.ROOT/'TASKS.md','owners':refs[cfg['teams']],'proof':refs[cfg['sample']]}
    entries[0]['proof']='See the market check'
    for kind in ('growth','plan','work','owners','proof','handoff'):assert p.blob(t[kind])
    assert len(entries)==6 and all(k in t for k in (s['link']for s in entries))
    files.extend(refs.values())
    return doc,t,files,src
def render(doc,t,path):
    model=dict(doc,links={k:quote(os.path.relpath(f,path).replace('\\','/')) for k,f in t.items()})
    template=p.blob(F/'Progress.html').decode()
    assert template.count('@@MODEL@@')==1
    return template.replace('@@MODEL@@',json.dumps(model,ensure_ascii=False).replace('<',r'\u003c')).encode()
def run(action,key,args):
    assert action in ('preview','publish','verify')
    doc,t,files,src=validated(key)
    draft=render(doc,t,F)
    page=render(doc,t,p.OUT)
    a,b=p.sha(draft),p.sha(page)
    dest=r.dest
    archive=F/('Previous-'+src[:12]+'.txt')
    preview=F/('Draft-'+a[:12]+'.html')
    if action=='preview':
        assert not args and p.h(dest)in (src,b)
        print(p.save(preview,draft,True),b)
        return
    assert args==[a,b]and p.blob(preview)==draft
    qa=F/('QA-'+a[:12]+'-draft.json')
    layout=json.loads(p.blob(qa))
    assert layout['pin']==a and layout['reader']==p.h(F/'layout3.cjs')
    assert layout['coverage']==84 and len(set(layout['widths']))==14
    if action=='publish'and p.h(dest)==src:
        assert p.save(archive,p.blob(dest),True)==src
        tmp=p.OUT/('Roadmap-'+b[:12]+'.tmp')
        assert p.save(tmp,page,True)==b and p.h(dest)==src
        os.replace(tmp,dest)
    assert p.h(archive)==src and p.blob(dest)==page
    if action=='verify':
        assert p.data('QA-'+b[:12]+'-installed.json')=={**layout,'pin':b}
    files.extend([qa,archive])
    audit={'base':base,'prior':src,'page':b,'preview':a,'source':{f.relative_to(p.ROOT).as_posix():p.h(f)for f in files}}
    print(a,b,p.save(F/('Proof-'+b[:12]+'.json'),p.encode(audit),action=='publish'))
if __name__=='__main__':
    assert sys.flags.isolated and __debug__ and sys.version_info[:2]==(3,12)
    run(sys.argv[1],sys.argv[2],sys.argv[3:])
