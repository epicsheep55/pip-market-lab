"""Connect the aggregate review counts to the offline reader."""
from audit import *
from totals import proof,table,EXPECTED
import base64,subprocess
APP=ROOT.parents[2]/'pip-marks/dashboard/web'
OUT=ROOT.parents[3]/'outputs/Pip-Leap/Vetoes'
def page(inputs,example=False):
    html=read(ROOT/'risk.html').decode()
    css=read(ROOT.parent/'weekly'/'reader.css').decode()+'\n'+read(ROOT/'risk.css').decode()
    css=css.replace('__FONT__',base64.b64encode(read(APP/'manrope.woff2')).decode())
    links='<a href="Counts.csv">Counts ↓</a><a href="Protocol.md">Method</a><a href="Readme.md">Verification</a>'
    if example:links='';html=html.replace('<h1>','<h1>EXAMPLE · ')
    for k,v in [('STYLE',css),('STATE','Synthetic check' if example else 'Reference only · No orders'),
                ('DATA',encode(inputs).decode().replace('<','\\u003c')),('JS',read(ROOT/'risk.js').decode()),('LINKS',links)]:
        p='__'+k+'__';need(html.count(p)==1,k)
        html=html.replace(p,v)
    need(all(s not in html for s in ('https:','http:','fetch(','WebSocket','XMLHttpRequest')),'network')
    return html.encode()
def checks(site):
    return ''.join(sha256(b).hexdigest()+'  '+n+'\n' for n,b in sorted(site.items())).encode()
def get_data(name):
    begin,end,base,prior=ready_for(name,EXPECTED)
    obj=json.loads(read(ROOT/('saved-'+name+'.json')))
    need(set(obj)=={'block','begin','end','code','verified','counts','window_sha','framing','issues'},'fields')
    need((obj['begin'],obj['end'],obj['block'])==(begin,end,name)and obj['code']==EXPECTED and obj['verified']==PLAN,'source')
    need(digest(base)==obj['window_sha']and proof(obj['counts'])==prior['stats']['whole']['reviews'],'totals')
    need(len(obj['framing'])==2 and all(type(x)is int and x>=0 for x in obj['framing']),'source lines')
    need(all(k in {'candidate_records','other','state','checksum','identity','cycle','ballot','wallet role','malformed','duplicate'}
        and type(v)is int and 0<=v<10**9 for k,v in obj['issues'].items()),'diagnostics')
    need(obj['issues'].get('candidate_records',0)>=prior['stats']['whole']['reviews'],'records')
    need(obj['counts']['base'].get('reviews',{}).get('mints',0)==prior['stats']['mints'],'mint count')
    return obj
def save(folder,site,mode):
    need(mode in ('test','stage','publish','verify') and folder==folder.resolve(),'target')
    if mode!='verify':folder.mkdir(exist_ok=True,parents=True)
    for k,b in site.items():
        f=folder/k
        need(f.parent==folder and f.resolve()==f,'file')
        if mode=='test':f.write_bytes(b)
        elif not f.exists()and mode!='verify':
            with f.open('xb')as g:g.write(b)
        need(read(f)==b,'changed '+k)
    need(set(x.name for x in folder.iterdir())==set(site),'extra files')
def replay(folder):
    result=subprocess.run([sys.executable,'-B','-X','utf8','totals.py'],capture_output=True,text=True,timeout=12,cwd=folder)
    need(result.returncode==0,result.stderr[-210:])
    print(result.stdout.strip())
def build(label,mode):
    need(label in ('a','b')and mode in ('stage','publish','verify'),'mode')
    tag='First'if label=='a'else 'Both'
    blocks=[get_data(s) for s in ('a' if label=='a'else 'ab')]
    site={name:read(ROOT/name) for name in ('Protocol.md','Plan.json','Code.json','totals.py')}
    site.update({'Counts.json':encode(blocks),'Counts.csv':table(blocks),'Vetoes.html':page(blocks),
      'Manrope-license.txt':read(APP/'manrope-LICENSE.txt'),
      'Readme.md':b"""# Interpreting the two veto votes

[Open the reader](Vetoes.html). Select a period and then the unit. The large figures at the top always count repeated reviews. The charts switch between reviews and distinct tokens. A token can recur within a period or appear on more than one line. No sums across periods are used to estimate unique coins.

- The nine original market votes include both mandatory checks. Seven or more YES votes without both risk approvals cannot advance. The three remaining roles require a fresh wallet review.
- The table counts four combinations. A rejection by both counts once under both. A deliberate quote deferral can follow an earlier failure and cannot explain that earlier failure.
- An ambiguous reason stays unresolved. A threshold or missing sale flag describes the recorded inputs and cannot establish fraud.
- The pricing and holder checks in the market-strength research are a different comparison.

Run `python -B totals.py` in this directory with Python 3.11 or newer. It verifies the published hashes and the arithmetic between the cross-tabulation, veto marginals, stated reasons, role totals and CSV. This is an offline report. Individual histories are withheld, so the public arithmetic cannot prove the original market inputs. Eight synthetic tests and 2,700 generated contexts compared the internal classifiers with the original risk voters before the first block closed.
"""})
    site['SHA256SUMS.txt']=checks(site)
    demo=ROOT/tag
    save(demo,site,'stage'if mode=='stage'else 'verify')
    replay(demo)
    if mode!='stage':
        save(OUT/tag,site,mode)
        replay(OUT/tag)
    print(tag,mode,sha256(site['Counts.json']).hexdigest())
def fixtures():
    from test_audit import sample,veto,claimed,NOW
    empty=breakdown([],{});records=[]
    risk_args=[{},dict(contract_safe=False),dict(age_minutes=None),dict(top10_pct=45),
               dict(creator=''),dict(mint_disabled=False,freeze_disabled=None),
               dict(lp_locked_pct=88),dict(liquidity_usd=10),dict(largest_pct=11),
               dict(top10_pct=3,dev_dumps=1)]
    gates=[({},None),({'quote_status':sorted(DEFER)[1]},sorted(DEFER)[1]),({},'Missing full entry and exit quotes'),
      ({'sol_change_pct':-10.5},'24h BTC +1.0% SOL -10.5% range 3.0%'),({},'Unexpected'),
      ({'migration_verified':False,'migration_status':'pending'},'Migration check failed · pending')]
    n=0
    for rg in risk_args:
        for entry,note in gates:
            n+=1;r=sample(n,mint='Unit'+str(n%9),**rg,**entry)
            reason=veto(r)
            roles=[name for name in RESEARCH if name not in (RUG,MACRO)][:n%8]
            records.append(claimed(r,reason['reason']if reason['vote']=='NO'else None,note,roles))
    counts=review(records,NOW,NOW+300*n+30)[0]
    blocks=[]
    for i,(a,b) in enumerate(verify()['study']):
        obj=counts if not i else empty
        size=proof(obj)
        blocks.append(dict(block='ab'[i],begin=a,end=b,verified=PLAN,code=EXPECTED,counts=obj,framing=[0,0],
            issues={'candidate_records':size+3}))
        save(ROOT/('fixture'+str(i)),{'Vetoes.html':page(blocks,True),'Counts.json':encode(blocks)},'test')
        print(i,size)

if __name__=='__main__':
    if sys.argv[1:]==['test']:fixtures()
    else:build(*sys.argv[1:])
