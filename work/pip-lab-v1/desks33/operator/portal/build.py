"""Build four reproducible offline research reports with no live dependencies."""
from pathlib import Path
from fractions import Fraction
from decimal import Decimal
from hashlib import sha256
from urllib.parse import urlsplit
from base64 import b64encode
import csv, io, json, re, runpy, sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
ROOT=HERE.parents[4]
OUT=ROOT/'outputs'
PINS={
   "desks33/ticket/model.py": "9391e58e12e876b0a69e3be2d457ddd345fecf2ce053bc5e31caf0451429aebf",
   "desks33/ticket/Table.json": "7f75a4870039f1442c23a3f533a3013fb230e07e19c213c041d8e0c434f9108a",
   "desks33/ticket/Assumptions.json": "18e880bd98d08bedb5847f1733472f4a0ab2bd23a962893fbdcb407879e7fd9d",
   "desks33/ticket/Audit.json": "ef46b16caaef7e7eb2c31ea5e914aa97c1329cbe3bdf03ec67a4614e97d9b0c1",
   "desks33/follow/Gaps.json": "4160560d99bdcc4ffb257567512e27d27265dfc6b68bfc305b65f2a7d4eaaecc",
   "desks33/energy/Owner.json": "f069f30a202ce3a0624dc582368096a3ce52e2c949593f25affe01ebace63a8d",
   "desks33/energy/Cards.json": "cdf84b89a6944e4c502a8eee2ab131f13c6eca39ba587d49f75c921bc31fc41a",
   "desks33/energy/Lease.json": "8bbfa22884e107849315f75d589221771caa98acb8f48fe094cb9c76a1e22bbf",
   "desks33/energy/Thresholds.json": "58bf7d1120681afd0055fadc7574d7a69553da2e1f917c56ee5e7c069b3f8651",
   "desks33/operator/StockReview.json": "1099a5f31eeaafc0ca0966ea57664397cc938e166218fedc8b4adcf8d9499736",
   "desks33/operator/Team.json": "0151c4170f4364f3f6a5ca9d18df3992a391f6587d297119f4749cb70263d327",
   "desks33/crypto/Result.json": "17033282065ef146d8ace5774913cd47f4955e8135eccd868d1844b1828c7c19",
   "desks33/dependence/Summary.json": "64bfb908917f557283dd5f1695b43afc223a6d364fffa80208665a8e50289f02",
   "desks33/route_roles/Summary.json": "5a3bf5c31845a235f2fb96411bcb05897ca9848cb0635942cd86c3863a418493",
   "desks33/diversify/Summary.json": "6fd0564bec3939557039d9ae0d61b737184e77cf84053f77b7feaeceae9f69f3",
   "desks33/diversify/Months.csv": "6bda8d04b48163d116b19fbb6af173dacc3bd99dce1cebe258d3cef55853aaa0",
   "desks33/stock_trial/Summary.json": "51de485153348face4d16ff73c30be435f78dbcb2848eab1d2f98c19f4e3c005",
   "desks33/property/Result.json": "3628c84ccb334382e30732cf97b70d66742818cc80523354c85e88242503ea9e",
   "desks33/routes/Result.json": "d0268b0dd6449efc79fc7171cbfb7e005d150699af9a5210bf3b4f50d06b80b8",
   "desks33/rights/Result.json": "20420336be3365e29bac9b360433a69f6c16b6666c993c1d8a399fa802aca5c8",
   "desks33/reserves/Review.md": "0482dac5ba509e4ff7e9c09e4a85c60e37d229cd4be4fcd334dfd8ff646c4e18",
   "desks33/property/Cards.json": "aa0663be32bff729ab05d4b524057596e4629354c4808c64656464c99961273c",
   "desks33/reserves/Cards.json": "bcfeae1130cec61738654e2b4732f3cd62d3ea598bdb8110e50e7d57a7bd7a99",
   "desks33/rights/Cards.json": "2958bb2fdef3a63bb591a357b424b5a3b19c54027f2bd84d6f7f6d48e96c736f",
   "desks33/routes/Cards.json": "b0023fc0a5fc9d516551ed47b90a093cf23cd33f84a8bc2761c0ff552054487b",
   "world33/operator/Publication.json": "be6f099bac02a4ad6ab2c028e64f4096c5fd5d31ee3c99a3cd384783e4af1b57",
   "news33/visual/append.py": "3b30637955ab1ad52aa99709fd982a1bb9c5a52859d650eb0b9d586b48aca809",
   "news33/visual/history.js": "adea5134cb95eed464daf1406dfb9a671f78c07d8815f6875152b2d92c94ab57"
}
DEST=OUT/'Pip-Desk'

def need(q,why="Unexpected data or template"):
    if not q:raise ValueError(why)
def digest(raw):return sha256(raw).hexdigest()
def hashtext(raw):return b64encode(sha256(raw.encode('utf8')).digest()).decode('ascii')
def file(p):
    need(p.resolve()==p and p.is_file())
    return p.read_bytes()
def get(name):
    return json.loads(file(LAB/'desks33'/name))
def verified():
    for key,d in PINS.items():
        need(digest(file(LAB/key))==d,key)
def graph():
    result={}
    source=get('diversify/Summary.json')
    for case in source['accounts']:
        if case['policy'] not in ('Rotate','Split'):continue
        key='/'.join(case[k] for k in ('span','policy','cost'))
        need(key not in result and case['withdrawals_usd']=='0.00' and case['start_usd']=='40000.00')
        result[key]=dict(stats=case,path=[40000],available=[40000],labels=['Start'])
    months=csv.DictReader(io.StringIO(file(LAB/'desks33/diversify/Months.csv').decode('utf-8-sig')))
    for q in months:
        key='/'.join(q[k] for k in ('span','policy','cost'))
        if key not in result:continue
        v=result[key]
        v['path'].append(float(Decimal(q['liquid']).quantize(Decimal('0.01'))))
        v['available'].append(float(Decimal(q['cash']).quantize(Decimal('0.01'))))
        v['labels'].append(q['month'])
    need(len(result)==8)
    for name,v in result.items():
        year=2020 if name.startswith('Long') else 2024
        need(v['labels']==['Start']+[f'{year+i//12:04d}-{1+i%12:02d}' for i in range(v['stats']['months'])])
        need(len(v['path'])==len(v['labels'])==len(v['available']) and v['path'][-1]==float(v['stats']['end_usd']))
    for change in source['comparisons']:
        r=result['/'.join([change['span'],'Rotate',change['cost']])]
        r['difference']=change['rotate_less_split_usd']
        r['without_best']=dict(asset=change['best_asset'],end=change['excluded_end_usd'])
    need(result['Long/Rotate/Base']['available'][12]==344.24)
    return result

def homes():
    data=get('property/Result.json')
    out={}
    for stage,names in [('direct','annual_cash_ils rent_needed_ils minimum_reserve_ils ending_usd gain_usd'),
                        ('listed','receipt_ils income_ils returned_capital_ils ending_usd gain_usd spent_ending_usd')]:
        bucket=[]
        for q in data[stage]:
            if q.get('vacant')==12:continue
            need(q['status']=='modeled' and q['hypothetical'] and q['budget_usd']==40000)
            entry={k:float(Fraction(q[k])) for k in names.split()}
            entry['id']=q.get('mode','stress' if q.get('stress') else str(q.get('vacant')))
            entry['stress']=entry['id']=='stress'
            if stage=='direct':
                due=Fraction(q['rent_needed_ils'])
                # Never quote a cash break-even threshold below the exact amount.
                entry['rent_needed_ils']=-(-due*100//1)/100
                need(Fraction(str(entry['rent_needed_ils']))>=due)
            bucket.append(entry)
        need(len(bucket)==len(set(x['id']for x in bucket))==4)
        out[stage]=bucket
    return out
def cost_examples():
    # Invented declared grid. All accounting uses whole cents or agorot.
    plan=runpy.run_path(str(LAB/'desks33/ticket/model.py'))
    need(plan['table']()==get('ticket/Table.json'))
    choices={}
    for label,budget in [('8',800),('15.85',1585),('40000',4000000)]:
        choices[label]={}
        for market in ('US','IL'):
            us=market=='US'
            t=plan['ticket'](market,budget)
            entry=dict(buy=t['buy_price'],minimum=t['min_budget'],debit=t['debit'],
                idle=t['idle'],count=t['units'],scale=t['scale'],even=t['be_price'],positive=t['positive_price'])
            choices[label][market]=entry
            if not t['units']:
                need(label=='8' and market=='IL' and t['status']=='ineligible')
                continue
            values=[]
            for step in range(-100,101):
                tick=t['buy_price']+step*(5 if us else 1)
                gross=t['units']*tick//t['scale']
                post=gross-max(5 if us else 100,(gross+999)//1000)
                credit=post if us else post*399//1400
                net=credit-t['debit']
                need(credit>=0 and (net>=0)==(tick>=t['be_price']) and (net>0)==(tick>=t['positive_price']))
                values.append(dict(credit=credit,net=net))
            need(values[114]==dict(credit=t['recovery'],net=t['net']))
            entry['rows']=values
    return choices

def energy():
    energy_cards=get('energy/Cards.json')
    need(len(energy_cards)==2 and all(c['basis']=='assumption' for c in energy_cards))
    cards=[dict(folder='energy',**{k:c[k]for k in ['category','name','type','id','cash_note','work','downside','test']}) for c in energy_cards]
    panels={}
    for name,row in get('energy/Owner.json')['cases'].items():
        if not name.endswith('-base'):continue
        s,e=row['totals'],row['entry']
        need(len(row['rows'])==120 and row['status']=='illustration' and e['start_usd']==4000000)
        panels[name]=dict(outlay=e['setup_usd'],saved=s['saved'],received=s['received'],local=s['cash_after_costs_ils'],
            topup=s['topup_usd'],change=s['exits']['3.60']['cash_change_usd'],first=s['first_topup'],combined=s['with_savings_usd'])
    leases={}
    cases=get('energy/Lease.json')
    for code in ['regular','default','half']:
        s=cases[code]
        need(s['status']=='complete' and s['initial_usd']==4000000 and s['actual_residual_ils'] is None)
        leases[code]=dict(received=s['received_ils'],count=s['collected_count'],pending=s['pending_earned_ils'],
            change=s['exits']['3.60']['gain_usd'],recovered=s['recovery'],reversal=s['reversal'])
    need(leases['default']['pending']==0 and leases['regular']['pending']==66000)
    need(len(panels)==4 and len(leases)==3 and leases['regular']['change']==494844)
    return dict(panels=panels,leases=leases,cards=cards)

def aftermath(facts):
    proof=get('follow/Gaps.json')
    need(proof['status']=='missing' and proof['decision_utc']==facts['asof'] and proof['live_authority'] is False)
    need(proof['summary']==dict(denominator=20,observed=0,gap=10,risk_hold=4,archive=6))
    identify=lambda q: (q['country'],q['venue'],q['symbol'],q['stage'])
    need(sorted(map(identify,facts['stocks']))==sorted(map(identify,proof['observations'])))
    need(all(r['pair'] is None for r in proof['observations']))
    return {key:proof[key] for key in ('summary','windows','decision_utc')}

def packet():
    facts=get('operator/StockReview.json')
    # Preserve checked, named public facts only. Omit internal IDs and supplier traces.
    need(len(facts['events'])==24 and len(facts['stocks'])==20 and facts['live_authority'] is False)
    need(all(item['orders']==0 and len(item['checks'])==12 for item in facts['stocks']))
    for doc in facts['events']:
        for row in doc['listings']:row.pop('instrument_id')
        u=urlsplit(doc['url'])
        need(u.scheme=='https' and u.hostname==u.netloc)
    for obj in facts['calendar']:need(urlsplit(obj['source_url']).scheme=='https')
    hist=get('dependence/Summary.json')
    day=hist['public_day']
    need(day['rows']==5073 and day['approved']==11 and day['ten_or_more']==12)
    need(hist['dependence']['identical_decisions']==['MACRO_CHIEF','SNIPER_EXEC','EXIT_MANAGER'])
    short=get('crypto/Result.json')
    role_names={'DEV_WATCHER':'Holder stability','X_SENTIMENT':'Price strength','TG_SCANNER':'Pool stability'}
    need(short['live_authority'] is False and short['original']['approvals']==0 and len(short['roles'])==12)
    need(short['original']['final_diagnostic_plan_calls']==144 and short['proposed']['final_diagnostic_plan_calls']==72)
    route=get('route_roles/Summary.json')['coverage']
    need(route['assigned']==3 and route['new_approvals']==0 and route['previous_holds_preserved']==36)
    cards=[]
    for folder in ['rights','reserves','routes','property']:
        for c in get(folder+'/Cards.json'):
            need(c['basis']=='assumption' and re.fullmatch('[a-z0-9-]+',c['id']))
            cards.append(dict(folder=folder,**{k:c[k]for k in ['category','name','type','id','cash_note','work','downside','test']}))
    need(len(set(c['id']for c in cards))==len(cards)==10)
    tested=get('stock_trial/Summary.json')
    strategy=tested['cases']
    delta={k:tested['change_vs_controls']['full_'+fee]['equal'] for k,fee in [('lower','1'),('standard','5'),('stress','20')]}
    need(delta['standard']=='-7341.39' and delta['stress']=='-8441.73')
    need(strategy['filter']['fresh_years']['reached_88000']==0)
    need(get('operator/Team.json')['agents']==33)
    return dict(tickets=cost_examples(),energy=energy(),follow=aftermath(facts),review=facts,history={k:hist[k] for k in ('public_day','dependence')},
        replay=dict(roles=short['roles'],original={'rows':short['original']['rows']}),route=route,roleNames=role_names,
        paths=graph(),stockTrial=strategy,stockDelta=delta,property=homes(),cards=cards)

def main_page():
    payload=json.dumps(packet(),ensure_ascii=True,sort_keys=True,allow_nan=False,separators=(',',':'))
    payload=payload.replace('<',r'\u003C').replace('>',r'\u003E').replace('&',r'\u0026')
    script=(HERE/'desk.js').read_text(encoding='utf8').strip()
    styles=(HERE/'theme.css').read_text(encoding='utf8').strip()
    need(not re.search(r'</(?:style|script)|\bfetch\s*\(|document\.write|localStorage|XMLHttpRequest|serviceWorker|navigator\.sendBeacon|WebSocket',script+styles,re.I))
    page=(HERE/'index.html.in').read_text(encoding='utf8')
    for key,v in [('CSS_HASH',hashtext(styles)),('JS_HASH',hashtext(script)),('STYLE',styles),('SCRIPT',script),('DATA',payload)]:
        marker='@'+key+'@'
        need(page.count(marker)==1)
        page=page.replace(marker,v)
    return page.encode('utf8')

def siblings():
    patch=runpy.run_path(str(LAB/'news33/visual/append.py'))['apply']
    release=json.loads(file(LAB/'world33/operator/Publication.json'))
    result={}
    for name,details in release.items():
        blob=file(OUT/'Pip-Strategies'/name)
        need(digest(blob)==details['sha256'])
        page=patch(blob.decode('utf8'))
        if 'x-dns-prefetch-control' not in page.lower():
            page=page.replace('</head>','<meta http-equiv="x-dns-prefetch-control" content="off">\n</head>',1)
        for item in ('Companies.html','Lab.html','ThreeDays.html'):
            page=page.replace('href="'+item+'"','href="../Pip-Strategies/'+item+'"')
        anchor='income' if name=='Participation.html' else 'stocks'
        css=('.pipbar{display:flex;gap:14px;align-items:center;flex-wrap:wrap;justify-content:space-between;'
             'padding:10px max(16px,4%);background:#0a1017;border-bottom:1px solid #2c3947;color:#b5c3d0;'
             'font:13px/1.4 "Segoe UI",system-ui,sans-serif}.pipbar a{color:#7de7c4;text-decoration:none;'
             'font-weight:600}.pipbar a:hover{text-decoration:underline}.pipbar a:focus-visible{outline:3px solid #65f0c3}')
        bar='<div class="pipbar"><a href="Pip.html#'+anchor+'">← Back to Pip</a><span>Research only · 30 Dec 2026</span></div>'
        need(page.count('style-src ')==1 and page.count('</head>')==1)
        page=page.replace('style-src ', "style-src 'sha256-"+hashtext(css)+"' ",1) if "style-src 'unsafe-inline'" not in page else page
        page=page.replace('</head>','<style>'+css+'</style>\n</head>',1)
        page,n=re.subn(r'(<body(?: [^>]*)?>)',lambda m:m[1]+bar,page,count=1)
        need(n==1)
        result[name]=page.encode('utf8')
    return result
def pages():
    verified()
    out=siblings()
    out['Pip.html']=main_page()
    need(set(out)=={'Pip.html','Stocks.html','Participation.html','Holdings.html'})
    for name,raw in out.items():
        page=raw.decode('utf8')
        need("default-src 'none'" in page and "form-action 'none'" in page)
        need(not re.search(r'<(?:form|iframe|embed|object|image|img)\b|<script[^>]+\bsrc=',page,re.I))
        for kind,pure in re.findall(r'<(style|script)>(.*?)</\1>',page,re.S):
            need("'sha256-"+hashtext(pure)+"'" in page or (kind=='style' and "style-src 'unsafe-inline'" in page))
    return out
def write(target,data,create):
    if create and not target.exists():
        with target.open('xb')as s:s.write(data)
    need(file(target)==data,'Existing file differs: '+target.name)
def run():
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    need(sys.argv[1:] in ([],['publish'],['draft']))
    cmd=sys.argv[1:] or ['verify']
    result=pages()
    receipt={k:{'sha256':digest(raw),'bytes':len(raw)} for k,raw in result.items()}
    folder=(HERE/'draft') if cmd==['draft'] else DEST
    if cmd in (['draft'],['publish']):folder.mkdir(exist_ok=True)
    need(folder.resolve()==folder and folder.is_dir())
    for name,raw in result.items():
        if cmd==['draft']:
            p=folder/name
            need(p.resolve()==p)
            p.write_bytes(raw)
        else:
            write(folder/name,raw,cmd==['publish'])
    if cmd!=['draft']:
        write(HERE/'Release.json',(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode(),cmd==['publish'])
    print({n:q['sha256'][:16]for n,q in receipt.items()})
if __name__=='__main__':run()
