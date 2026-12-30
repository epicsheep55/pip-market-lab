"""Replace only a known offline roadmap, after checking receipt identities and the draft layout."""
from pathlib import Path
from urllib.parse import quote
import sys,json,os,re,runpy
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
import revise as version
p=version.p
base='9b77c789858088851403a6ab1c5b835c3ec7dff07654d64dc23455c3e35094c3'
def validated(name):
    assert re.fullmatch('[A-Z][a-zA-Z0-9]{1,28}',name)
    cfg=p.data(name+'.json')
    src=cfg['prior']
    assert re.fullmatch('[a-f0-9]{64}',src)
    assert p.sha(version.render(p.OUT))==base and p.h(F/('Proof-'+base[:12]+'.json'))=='c86772c7261f112ff69758d8a4870fae87391e71bda975a181f1c1d79ff34aa7'
    if src!=base:
        prior=p.data('Proof-'+src[:12]+'.json')
        assert prior['page']==src and prior['base']==base
    doc=version.updated()
    entries=doc['steps']
    files=[F/i for i in ('MarketDesk.html','market_desk_layout.cjs','market_render.py','market_desk.py','Next.json',name+'.json')]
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
    doc['lead']='No strategy has passed yet. Four small simulated gains all depended on the same XRP trade.'
    assert len(cfg['notes'])==6
    for s,note in zip(entries,cfg['notes'],strict=True):
        assert type(note)is str and 10<=len(note)<=340
        s['observation']=note
    t={**version.t,'work':p.ROOT/'TASKS.md','owners':refs[cfg['teams']],'proof':refs[cfg['sample']]}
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
    from decimal import Decimal as D,ROUND_HALF_UP
    import csv,io
    def readcsv(k):
        return list(csv.DictReader(io.StringIO(p.blob(refs[k]).decode('utf-8-sig'))))
    def obj(k):return json.loads(p.blob(refs[k]))
    for tag,digest in [('Fifteenth','93feef0bed5896f97adddd7037de153b59c0b0eec47d3007bae4e0e78d7698d9'),
                       ('Sixteenth','dea22a3dc0156e625f502b7022779f5296a52f661e2b3a262385a0fbfd30eef6')]:
        filename='ops/'+tag+'.json'
        assert p.h(refs[filename])==digest
        archived=obj(filename)
        assert not archived['step_credit'] and not archived['strategy_accepted'] and archived['verified_trades']==0
    first['next']=obj('evidence/round59/Result.json')['step_one']['next_action']
    first['what']='Can we verify the same market, prices and costs together?'
    first['fail']='If the first qualifying case expires or fails a check, keep that result. A later opportunity needs a separate review.'
    first['todo'][1][2]='Keep the first qualifying record in order. An independent reviewer must match the asset, pool, migration source and votes. Verify the market and migration within 90 seconds at both scan and review.'
    first['todo'][2][2]='Match both price receipts to the same review. Buy with 0.500000 USDC, then price the sale of its exact promised minimum. Check the routes, 0.74% requested tolerance, 1% impact limit and expiry. At most 12 seconds between requests and 60 seconds old.'
    first['todo'][3][2]='Confirm costs independently. Keep the entry within 62¢ including setup and rent. The minimum sale less both sides’ charges must recover at least 47.5¢ before rent. Count each charge once and assume no refund.'
    lessons={'ballotSource':'execution/round59/Review.md','amountSource':'steps/threshold/README.md',
            'priceLesson':'costs/round59/Review.md','setupLimits':'costs/round57/Review.md',
            'basisLink':'evidence/round59/Review.md','carryLink':'robustness/round57/Review.md',
            'skipLink':'robustness/round59/Review.md','yesterdayLink':'ideas/round57/Review.md',
            'threeDaysLink':'ideas/round59/Review.md','twoDaysLink':'ideas/round61/Review.md',
            'holdCheck':'ops/Seventeenth.md'}
    for key,value in lessons.items():t[key]=refs[value]
    v=obj('execution/round59/Results.json')
    assert v['role_combinations']['qualified']==11 and v['role_combinations']['patterns']==4096 and v['observed_votes']==0
    doc['ballots']=dict(required=v['role_combinations']['required'],examples=v['synthetic'])
    assert doc['ballots']['examples']['reference_515000']['yes']==9
    a=obj('costs/round59/Results.json')
    assert a['fictional'] and a['new_observations']==0 and a['counts']['weighted_immediate_nonloss']==0 and a['counts']['weighted_comparisons']==78
    assert len(a['rows'])==len({(v['back'],v['size'],v['bridge'])for v in a['rows']})==12
    doc['deposits']=[{k:r[k] for k in ('back','size','bridge','opening','immediate','released','close_gain_max','recover_locked')} for r in a['rows']]
    for r in doc['deposits']:
        assert (r['close_gain_max']==169438 if r['back']==516152 else r['close_gain_max'] is None)
    def pick(s):
        result={'full':{'0':{},'200':{}},'restart':{'0':{},'200':{}}}
        items=readcsv('ideas/round'+s+'/Accounts.csv')
        assert len(items)==8 and len({(v['window'],v['feed'],v['micro'])for v in items})==8
        for r in items:
            assert not int(r['missing']) and not int(r['unresolved'])
            nums={k:str(D(r[k]).quantize(D('0.00001'),rounding=ROUND_HALF_UP)) for k in ('cash','no_best','no_asset')}
            result[r['window']][r['micro']][r['feed']]=dict(nums,sales=int(r['sales']))
        assert all(set(feeds)=={'kucoin','binance'} for by_fee in result.values() for feeds in by_fee.values())
        return result
    doc['other']={k:pick(n) for k,n in [('guard','57'),('hold72','59'),('hold48','61')]}
    assert all(D(row['no_best'])<8 for charges in doc['other']['guard']['restart'].values() for row in charges.values())
    assert all((row['sales'],venue) in {(91,'kucoin'),(89,'binance')}for charges in doc['other']['hold72']['full'].values() for venue,row in charges.items())
    doc['lead']='No rule has passed every check. The three-day hold gained on both long histories, then lost on one source in the shorter test.'
    assert p.h(refs['ops/Seventeenth.json'])=='c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a'
    study17=obj('ops/Seventeenth.json')
    assert study17['repeated_three_day_sales']==60 and study17['marked']==29566 and not study17['strategy_accepted']
    drops=readcsv('costs/round61/Summary.csv')
    assert len(drops)==len({(x['window'],x['micro'],x['feed']) for x in drops})==8
    doc['fallLimit']=100
    for v in drops:
        row=doc['other']['hold72'][v['window']][v['micro']][v['feed']]
        assert int(v['sales'])==row['sales'] and D(v['cash']).quantize(D('0.00001'),rounding=ROUND_HALF_UP)==D(row['cash'])
        assert 0<D(v['settled_drop'])<D(v['marked_drop'])<D(1)
        for k in ('settled','marked'):row[k]=str((D(v[k+'_drop'])*100).quantize(D('.01'),rounding=ROUND_HALF_UP))
    t['drawdownLink']=refs['costs/round61/Review.md']
    t['samePath']=refs['execution/round62/Review.md']
    t['overlapLink']=refs['evidence/round61/Review.md']
    first['proof']='Read the latest market check'
    first['link']='latestReceipt'
    doc['lead']='All 12 long simulations of one, two and three-day holds gained after costs. None passed every check.'
    ds=readcsv('ideas/round61/Durations.csv')
    assert p.h(refs['ideas/round61/Durations.csv'])=='4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc'
    assert len(ds)==24
    doc['tough']={}
    for win in ('full','restart'):
        doc['tough'][win]={}
        for days in ('24','48','72'):
            rows=[v for v in ds if v['window']==win and v['hours']==days and v['micro']=='200']
            assert len(rows)==2 and {v['feed']for v in rows}=={'kucoin','binance'}
            doc['tough'][win][days]=[sum(D(v[k])>8 for v in rows)for k in ('cash','no_best','no_asset')]
    assert doc['tough']['restart']['24'][:2]==[2,0]
    study=obj('steps/amounts/Agreement.json')
    assert study['agree']
    evaluation=runpy.run_path(str(refs['steps/amounts/reconcile.py']))['check']()
    assert evaluation==study
    a=study['study']
    assert not any(a[k] for k in ('orders','live_authority','automatic_credit','verified_trades'))
    assert a['coverage']['ok'] and a['count']==a['all']['rows']
    doc['checksNow']={gate:{k:a[gate][k] for k in ('rows','markets','preliminary','approved','quote','risk')}for gate in ('all','exact50')}
    comparison=a['comparison']
    assert comparison['direct']+comparison['switch']+comparison['missing']==a['exact50']['markets']
    doc['comparisonNote']=('Count the first two half-USDC visits in each market. '
        +str(comparison['direct'])+' returned at the same size with no other size in between, '
        +str(comparison['switch'])+' returned after checking a different size, and '
        +str(comparison['missing'])+' had no second visit at this size.')
    t['latestReceipt']=refs['steps/amounts/README.md']
    assert p.h(refs['steps/amounts/Agreement.json'])=='1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb'
    assert not a['manual_market_review_needed'] and a['first'] is None and a['eligible_rows']==[]
    assert comparison['unresolved'] and (comparison['direct'],comparison['switch'],comparison['missing'])==(14,0,5)
    assert a['returns']['direct']['time_only']==10 and a['returns']['direct']['changed']==4
    assert a['exact50']['reasons']==dict(impact=17,safety=61,no_sale=7,bridge=1,wrong_pool=2)
    assert a['exact50']['rows']==88 and a['exact50']['preliminary']==20 and a['exact50']['quote']==0
    assert a['all']['rows']==151 and a['all']['preliminary']==34 and a['all']['quote']==1
    assert a['all']['risk']==0 and first['gone']==1 and entries[3]['gone']==0
    proposals=obj('steps/amounts/Rows.json')
    [leg]=[v for v in proposals if v['quote']]
    assert leg['macro_reason']=='cost' and leg['veto'] and not leg['macro']
    assert [leg[k] for k in ('principal','fee','back','threshold','ceiling')]==[820000,20000,793614,819000,7307]
    assert (leg['back']-leg['principal']*95//100)//2==leg['ceiling']
    assert leg['threshold']-leg['back']==leg['principal']*95//100+2*leg['fee']-leg['back']==25386
    impact=[r for r in proposals if r['principal']==500000 and r['quote_reason']=='impact']
    assert len(impact)==17 and sum(v['route_also']for v in impact)==12
    assert sum(v['side']=='buy' for v in impact)==10 and sum(v['side']=='sale' for v in impact)==7
    doc['scanFindings']={'all':'The only usable price summary was for 82¢. The minimum back was about 79.36¢. With 2¢ allowed each way, 81.90¢ was needed. Macro Chief blocked it. Nothing was charged here.',
        'exact50':'Of 88 reviews, 61 stopped at safety checks and 7 lacked a recent sale. Of the remaining 20, price impact blocked 10 buys and 7 sales. Two used the wrong pool and one had a bridge issue.'}
    doc['comparisonNote']='At 50¢, 14 of 19 markets returned at that size. Ten refreshed only the check time and four changed other fields. Five had no second visit at 50¢. None returned after a different size, so we cannot tell whether a size switch mattered.'
    first['measure']='market checks complete'
    first['next']='Verify the first fresh PumpSwap market that passes Migration, Rug Guard and Macro Chief without a veto. A second reviewer must confirm the same record.'
    doc['lead']='The 12 long tests of one, two or three days per trade all ended above $8 after modeled costs. None passed every check.'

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
    template=p.blob(F/'MarketDesk.html').decode()
    assert template.count('@@MODEL@@')==1
    return template.replace('@@MODEL@@',json.dumps(model,ensure_ascii=False).replace('<',r'\u003c')).encode()
def run(action,key,args):
    assert action in ('preview','publish','verify')
    doc,t,files,src=validated(key)
    draft=render(doc,t,F)
    page=render(doc,t,p.OUT)
    a,b=p.sha(draft),p.sha(page)
    dest=version.dest
    archive=F/('Previous-'+src[:12]+'.txt')
    preview=F/('Draft-'+a[:12]+'.html')
    if action=='preview':
        assert not args and p.h(dest)in (src,b)
        print(p.save(preview,draft,True),b)
        return
    assert args==[a,b]and p.blob(preview)==draft
    qa=F/('QA-'+a[:12]+'-draft.json')
    layout=json.loads(p.blob(qa))
    assert layout['pin']==a and layout['reader']==p.h(F/'market_desk_layout.cjs')
    assert layout['joins']==88 and layout["selections"]==88 and layout["checks"]==696 and layout["periods"]==220
    assert layout["segments"]==140 and layout["charges"]==154 and layout["additional"]==168
    assert [layout[k] for k in ('depositChecks','voteChecks','followups','freshViews')]==[168,98,168,28]
    assert layout['passBars']==252
    assert layout['fallChecks']==224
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
