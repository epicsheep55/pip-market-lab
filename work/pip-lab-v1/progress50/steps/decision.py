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
    files=[F/i for i in ('Decision.html','decision_layout.cjs','decision.py','Next.json',name+'.json')]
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
    size=json.loads(p.blob(refs['steps/size/Conditional.json']))
    assert not any(size[k] for k in ('fresh_price_pairs','live_authority','verified_trades','actual_fees'))
    assert len(size['rows'])==24 and len({(a['capital_cents'],a['tier_bps'],a['size'],a['bridge'])for a in size['rows']})==24
    assert all(a['required']<a['recover']if a['possible']else a['required']is None for a in size['rows'])
    doc['sizes']=[{k:a[k] for k in ('capital_cents','tier_bps','size','bridge','plan_cents','deposit','principal','recover','required','possible')} for a in size['rows']]
    first=entries[0]
    first['what']='Can we get a valid price to buy and sell on the same market?'
    if first['gone']==1:
        first['next']='Check both prices on a fresh PumpSwap market so the risk agents can decide. Keep the 50¢ practice test separate from the order size allowed by an $8 balance.'
        first['todo'][1][2]='At scan and review, require matching market and migration evidence at most 90 seconds old. Verify both risk approvals.'
    first['todo'][2][2]='Request a 50¢ buy and a sale of its exact minimum units within 12 seconds of the buy request. Both quotes must be unexpired, no more than 60 seconds old and on allowed routes.'
    first['todo'][3][2]='Limit the practice entry to 62¢ including setup. Check 95% recovery after charges. Keep locked deposits separate.'
    entries[1]['todo'][0][2]='Recalculate the exact amount for the intended balance, costs and reserves. Recheck both prices at that size.'
    status=json.loads(p.blob(refs['evidence/round35/Status.json']))
    assert (status['gone'],status['n'])==(first['gone'],first['n'])
    assert status['verified_trades']==entries[3]['gone'] and not status['live_authority']
    compare=json.loads(p.blob(refs['ops/Sixth.json']))
    assert not compare['live_authority'] and compare['verified_trades']==0
    assert p.h(refs['ops/Sixth.json'])=='b050293296b9901f0aa7ff85ddb815f167a5faec831437a83fb78199685ae796'
    doc['history']=compare['stats']
    assert set(doc['history'])=={'0','25','27','29','31','35','37'}
    study=json.loads(p.blob(refs['ops/Ninth.json']))
    assert not study['live_authority'] and study['verified_trades']==0
    f=study['sample']
    assert f['eligible']==0 and f['original_decisions']==179 and f['allowances']==30001
    doc['funnel']=f['funnel']
    doc['reasons']=f['reason_counts']
    assert doc['funnel']['market']==dict(done=first['gone'],total=first['n'])
    assert doc['funnel']['paper']==dict(done=entries[3]['gone'],total=entries[3]['n'])
    assert doc['funnel']==json.loads(p.blob(refs['evidence/round43/Progress.json']))
    doc['history']=study['stats']
    doc['order']=['0','daily','43','41','37','35','31','29','27','25']
    assert set(doc['order'])==set(doc['history'])
    audit=json.loads(p.blob(refs['ops/Tenth.json']))
    assert not audit['live_authority'] and audit['step_credit']==audit['verified_trades']==0
    assert audit['linked_sample']['market_sizes'][0]==55 and audit['linked_sample']['verified_labels']==17
    doc['cross']={name:{w:{key:n for key,n in tests.items() if key!='items'}for w,tests in d.items()}for name,d in audit['detail'].items()}
    assert set(doc['cross'])==set(doc['history'])
    assert doc['cross']['0']['full']==dict(both=21,sale_only=2,month_only=2,neither=11,n=36,free=6)
    assert doc['cross']['0']['restart']==dict(both=0,sale_only=0,month_only=0,neither=36,n=36,free=2)
    newest=json.loads(p.blob(refs['ops/Eleventh.json']))
    assert not newest['live_authority'] and newest['step_credit']==newest['verified_trades']==0
    assert p.h(refs['ops/Eleventh.json'])=='d7e0ba85ccd2f012c28afc1df33abfdd38bd67e60cf4a7ab86e8bc35601b955a'
    old=doc['history']
    assert all(v==newest['stats'][k] for k,v in old.items()if k!='0')
    doc['history']=newest['stats']
    doc['order'].insert(1,'47')
    doc['cross']=newest['detail']
    doc['periods']=json.loads(p.blob(refs['ops/Periods.json']))
    assert doc['periods']==runpy.run_path(str(refs['ops/periods.py']))['load']()
    assert set(doc['order'])==set(doc['cross'])==set(doc['history'])==set(doc['periods'])
    assert doc['cross']['0']['full']==dict(both=24,sale_only=3,month_only=2,neither=11,n=40,free=10)
    assert doc['cross']['0']['restart']==dict(both=0,sale_only=0,month_only=0,neither=40,n=40,free=4)
    latest=json.loads(p.blob(refs['steps/revisit/Agreement.json']))
    assert latest['scenario']['reject'] and not any(latest[k]for k in ('reviewed_market','price_credit','cost_credit','verified_trades','applied','live_authority'))
    record=latest['scenario']['totals']
    assert [record['all'][k]for k in ('rows','market','preliminary','usable','approved')]==[90,76,6,0,0]
    assert record['hidden']['rows']==32 and len(latest['scenario']['losses']['first_preliminary'])==1
    for name,d in doc['cross'].items():
        for w,tests in d.items():
            counts=doc['history'][name][w]['counts']
            assert tests['n']==doc['history'][name][w]['cases']
            assert tests['both']+tests['sale_only']==counts['no_best']
            assert tests['both']+tests['month_only']==counts['no_month']
    entries[1]['todo'][2][1]='Check both price feeds over the same dates'
    entries[1]['todo'][3][2]='Remove the strongest sale, then separately the strongest coin. Each result must stay above $8. The tenth rule failed this check.'
    entries[4]['what']='Untested until 100 verified paper trades and the required reviews.'
    doc['asof']=cfg['asof']
    previous=json.loads(p.blob(refs['ops/Thirteenth.json']))
    additions=json.loads(p.blob(refs['ops/Fourteenth.json']))
    assert p.h(refs['ops/Thirteenth.json'])=='96bb489fb421a047fdda112f9f04bcd360c6fd3a10cb79f9342a72aa76c7b33c'
    assert p.h(refs['ops/Fourteenth.json'])=='ef5d1f88c741a95f224dfb1c14820be6bd5dcd91f83f0071e7c51dec7d154739'
    for study in [previous,additions]:
        assert not study['live_authority'] and study['verified_trades']==study['step_credit']==0
        assert study['steps']==[[1,4],[0,1],[0,1],[0,100],[0,4],None]
        assert study['contributors']==50
    assert previous['roles']==additions['roles']
    doc['reserved']=previous['reserved']
    doc['failures']=additions['additional_failures']
    doc['peer']=additions['additional_rule']
    doc['shifted']=additions['sequence']
    assert additions['counts']['refresh']==33 and additions['changes']['material']==[8,10,22,58]
    assert previous['refresh_only']==34
    assert previous['market']['all']['rows']==60 and previous['market']['all']['approved']==0
    assert additions['exact50']['rows']==19 and additions['exact50']['sale_skipped']==3
    doc['lead']='No rule has proved it can grow $8 repeatedly. One XRP purchase kept four small simulated gains above zero.'
    assert len(cfg['notes'])==6
    for s,note in zip(entries,cfg['notes'],strict=True):
        assert type(note)is str and 10<=len(note)<=340
        s['observation']=note
    t={**r.t,'work':p.ROOT/'TASKS.md','owners':refs[cfg['teams']],'proof':refs[cfg['sample']]}
    for k in doc['history']:
        if k=='daily':continue
        t['hist'+k]=refs['evidence/round39/Review.md'if k=='0'else f'ideas/round{k}/Review.md']
    t['hist0']=refs['ops/Eleventh.md']
    t['audit']=refs['ops/Eleventh.md']
    t['revisit']=refs['steps/revisit/README.md']
    t['hist43']=refs['ops/Tenth.md']
    t['histdaily']=refs['evidence/round41/Review.md']
    t['diagnosis']=refs['execution/round43/Review.md']
    t['charges']=refs['costs/round43/Review.md']
    t['case']=refs['steps/size/README.md']
    t['scanReview']=p.OUT/'ScanReview.html'
    assert p.h(t['scanReview'])=='3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28'
    files.append(t['scanReview'])
    for key,asset in {'reserveFees':'costs/round51/Review.md','verifyDates':'robustness/round51/Review.md',
            'laterRule':'ideas/round55/Review.md','failureTest':'costs/round55/Review.md',
            'whySize':'evidence/round55/Review.md','whyImpact':'execution/round55/Review.md',
            'labNotes':'ops/Thirteenth.md'}.items():t[key]=refs[asset]
    entries[0]['proof']='See the 30-minute sample'
    for kind in ('growth','plan','work','owners','proof','handoff'):assert p.blob(t[kind])
    assert len(entries)==6 and all(k in t for k in (s['link']for s in entries))
    # Preserve the identity of stable support files. Central documents are edited as work advances.
    for kind,name,marker in [('work','TASKS.md',b'# Pip | Open work'),('plan','PLAN.md',b'# Pip | Owner decisions')]:
        path=t[kind]
        assert path==p.ROOT/name and path.resolve()==path and marker in p.blob(path)[:120]
    assert t['growth']==p.OUT/'Growth.html' and t['growth'].resolve()==t['growth']
    assert b'<html'in p.blob(t['growth'])[:500].lower()
    assert t['handoff']==refs['evidence/round6/Review.md']
    for f in t.values():assert f.resolve()==f and f.is_relative_to(p.ROOT) and p.blob(f)
    files.append(t['growth'])
    files.extend(refs.values())
    return doc,t,files,src
def render(doc,t,path):
    model=dict(doc,links={k:quote(os.path.relpath(f,path).replace('\\','/')) for k,f in t.items()})
    template=p.blob(F/'Decision.html').decode()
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
    assert layout['pin']==a and layout['reader']==p.h(F/'decision_layout.cjs')
    assert layout['joins']==88 and layout["selections"]==88 and layout["checks"]==696 and layout["periods"]==220
    assert layout["segments"]==140 and layout["charges"]==154 and layout["additional"]==168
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
