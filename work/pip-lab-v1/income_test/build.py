"""Bind published economic receipts into one local read-only report."""
from pathlib import Path
import sys,hashlib,json,csv,base64,re,os,html,io,math
from decimal import Decimal as D
F=Path(__file__).resolve().parent
LAB=F.parent
ROOT=LAB.parents[1]
OUT=ROOT/'outputs'/'Pip-Strategies'
FONT=LAB/'combined_scan/rev2/scratch/dashboard/web'
DATA={}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok,s):
    if not ok: raise ValueError(s)
def read(file):
    need(file.resolve()==file and file.is_relative_to(ROOT),'path')
    b=file.read_bytes();p=file.relative_to(ROOT).as_posix()
    need(DATA.setdefault(p,sha(b))==sha(b),'different digest')
    return b
def tab(name):return list(csv.DictReader(io.StringIO(read(LAB/'teams'/(name+'.csv')).decode('utf-8-sig'))))
def fields(r,cols):
    out={}
    for k in cols.split():
        x=r[k]
        if not x:out[k]=None;continue
        if x in ('True','False'):out[k]=x=='True';continue
        try:value=D(x)
        except Exception:out[k]=x
        else:
            need(value.is_finite(),'number')
            out[k]=int(value)if value==int(value)else float(value)
    return out
def select(files,**keys):
    rows=[r for r in files if all(r[k]==str(v)for k,v in keys.items())]
    need(len(rows)==1,str(keys))
    return rows[0]
def payload():
    root='income_retest/ledger/'
    main=tab(root+'AccountsUSD');months=tab(root+'MonthlyUSD')
    first=tab('income_retest/FirstBlockUSD')
    remove=tab(root+'OmissionsUSD')
    wait=tab('exit_capacity/ledger/Accounts')
    keys=set(a['case']for a in main)
    need(len(keys)==12 and len(main)==60 and len(months)==204,'totals')
    d={}
    for key in sorted(keys):
        seq=[fields(r,'month net paid sales stops wins over cash settled marked open_count open_debits')for r in months if r['case']==key]
        need(len(seq)==17 and seq[-1]['month']=='2026-12','dates')
        c=fields(select(first,case=key),'first_exit_exceeding_cap asset gross_sale_value cap completed_before_hour prior_net')
        c['months']=seq
        for period,i,j in [('year',0,12),('following',12,16),('sixteen',0,16),('partial',16,17)]:
            r=select(main,case=key,period=period)
            a=fields(r,'net paid retained sales trading_cost wins stops gap_stops gross taker rounding adverse open_debits open_positions settled free_cash marked start_settled marked_dd marked_dd_fraction loss_months goal_months full_payouts best_symbol best_symbol_net net_less_symbol exit_over combined_over sol_net sol_qualified')
            for col in ('sales','net','paid'):
                need(abs(a[col]-sum(x[col]for x in seq[i:j]))<.000001,col)
            need(abs(a['net']-(a['gross']-a['trading_cost']))<.000001,'net')
            need(abs(a['settled']-a['free_cash']-a['open_debits'])<.000001,'settled')
            need(abs(a['settled']+a['paid']-a['start_settled']-a['net'])<.000001,'payment')
            if i==0 and r['mode']=='retain':
                for typ in ('trade','month'):
                    u=select(remove,case=key,test=str(j)+'/'+typ)
                    a['omit_'+typ]=float(u['net'])
            if r['adverse_bp']in ('10','40') and r['mode']=='retain':
                u=select(wait,slots=r['slots'],bp=r['adverse_bp'],rule='patient',period=period)
                a['patient']=fields(u,'net completed delayed max_delay unmatched')
            c[period]=a
        d[key]=c
    small=tab('quantity_hold/Accounts')
    small_start=tab('quantity_hold/Checkpoints')
    s={}
    for bp in (0,10,40):
        r=select(small,window='prior',adverse_bp=bp,kind='lot')
        s[bp]=fields(r,'cash no_best exclusion_cash best_asset sales')
        s[bp]['with_partial']=float(select(small_start,case=f'all/{bp}/lot',path='primary',cutoff_exclusive='2026-12-28')['available_cash'])
    orig=tab('net_hold/Accounts')
    legacy={level:fields(select(orig,costs=level,rule='baseline',window='continuous'),'end_usd gross_usd reranked_net_usd')for level in ('standard','lower')}
    oracle=tab('income_bound/Summary')
    legacy['historical']=fields(select(tab('moving_size/AccountsUSD'),rate='standard',case='moving',months=12),'end_usd net_usd negative_months')
    legacy['filter']=fields(select(oracle,calendar='Adaptive',window='year',share='10%',mode='continuous',policy='oracle',cost='free'),'end average_month')
    legacy['october']=fields(select(oracle,calendar='Adaptive',window='year',share='10%',mode='budget',policy='all',cost='standard'),'net best_net')
    return dict(cases=d,small=s,legacy=legacy)
def save(p,b):
    need(p.resolve()==p and p.parent in (F,OUT),'outside scope')
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    need(p.read_bytes()==b,'preserve previous release')
def b64(b):return base64.b64encode(b).decode('ascii')
def src(n):return read(F/n).decode('utf-8').replace('\r\n','\n')
def link(d,base):return os.path.relpath(d,base).replace(os.sep,'/')+'/'
def render(at):
    s='\n"use strict";\nconst points='+json.dumps(payload(),ensure_ascii=True,separators=(',',':'),allow_nan=False)+';\n'+src('app.js')+'\n'
    tg=dict(JS=s,CSS=src('ui.css'),HASH=b64(hashlib.sha256(s.encode('utf-8')).digest()),LAB=link(LAB,at),OUT=link(OUT,at),
        FONT=b64(read(FONT/'manrope.woff2')),LICENSE=html.escape(read(FONT/'manrope-LICENSE.txt').decode('utf-8')))
    doc=re.sub(r'@@([A-Z]+)@@',lambda m:tg[m[1]],src('view.html'))
    need('@@'not in doc and '</script'not in s.lower(),'marks')
    for v in re.findall('href="([^"]+)"',doc):
        sub=v.partition('#')[0]
        if sub:
            need(not any(k in sub for k in (':','?','%','\\')),'link')
            dest=(at/sub).resolve()
            need(dest.is_relative_to(ROOT) and dest.is_file(),str(dest))
    return doc.encode('utf-8')
def build():
    names=[]
    for at,k in ((F,'Draft'),(OUT,'Delivery')):
        b=render(at)
        filename=k+'-'+sha(b)[:12]+'.html'
        save(F/filename,b)
        pins=(json.dumps(dict(file=filename,digest=sha(b),files=DATA),sort_keys=True,indent=1)+'\n').encode('utf8')
        save((F/filename).with_suffix('.json'),pins)
        print(filename,sha(b));names.append((filename,b))
    return names
if __name__=='__main__':
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'py3.12')
    if sys.argv[1:]==['data']:print(list(payload()['cases']))
    elif sys.argv[1:]==['preview']:build()
    elif len(sys.argv)==4 and sys.argv[1]=='release':
        (d,a),(f,b)=build()
        need(sys.argv[2:]==[sha(a),sha(b)],'draft pins')
        save(OUT/'Profit.html',b);print('released',sha(b))
    else:raise SystemExit('choose data, preview or release')
