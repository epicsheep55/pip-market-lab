"""December research comparison. Read only sealed local files. No trade interfaces."""
import csv,io,sys
from pathlib import Path
from decimal import Decimal as D, ROUND_HALF_UP
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'explore'))
from package import Report,need

def cents(n):
    return int((D(n)*100).quantize(D('1'),rounding=ROUND_HALF_UP))
def near(a,b):
    need(abs(D(a)-D(b))<=D('.0000001'), (a,b))
def pick(rows,**terms):
    return [r for r in rows if all(r[k]==str(v) for k,v in terms.items())]
def one(rows,**terms):
    a,=pick(rows,**terms)
    return a

def data(p):
    folder='teams/december_three/'
    a=p.obj(folder+'Receipt.json','023d69b095f39004adc50dea348a8aba5d795b39a4b0ff57205c41a92ef7d219')
    b=p.obj(folder+'independent/Match.json','7777b0a666ad19814d906b3b0597053e8495ff1f2fc3d1b2868325a89f3a1867')
    c=p.obj(folder+'independent/Additional.json','e1e120be98f148432ddaa9ed3de2110b1bc85a0f2939bbc1656170219bd43721')
    need(c['total_fields_excluding_keys']==10484 and c['total_rows']==2402,'review')
    rows={}
    for name in ['Annual','Bills','EachIssuer','Months','Positions','Withhold','Hold','Register']:
        k=name+'.csv'
        pin=a['sha256'][k]
        need(pin==c['additional_file_sha256'].get(name,b['table_sha256'].get('december_three/'+k)),k)
        values=p.read(folder+k,pin).decode('utf-8-sig')
        rows[name]=list(csv.DictReader(io.StringIO(values)))
        need(len(rows[name])==a['rows'][name],k)
    sums=p.obj(folder+'Summary.json',a['sha256']['Summary.json'])
    receipt=p.obj('article_control/Agreement.json','76660bd8a388ef8ebedb00d35f789d0743bf4945f5ab751df24227a4a8d13e65')
    need(receipt['fields']==194,'controls')
    control=p.obj('article_control/Results.json',receipt['checked']['Results.json'])
    reviewer=p.obj('article_control/independent/Receipt.json',receipt['checked']['independent/Receipt.json'])
    need(not control['upper_half_all'] and not control['promotion'],'decision')
    pack={}
    for cost in ('standard','higher'):
        s=sums[cost]['three']
        annual=pick(rows['Annual'],cost=cost,rule='three',mode='carry')
        need(len(annual)==10 and s['carry']['roundtrips']==30 and not s['fresh']['hits'],'years')
        prev=D(40000)
        out=[]
        for y in range(2016,2026):
            r=one(annual,year=y)
            places=pick(rows['Positions'],cost=cost,rule='three',mode='carry',year=y)
            need(len(places)==3 and len({t['ticker'] for t in places})==3,'positions')
            near(prev,r['open'])
            near(prev+D(r['gain']),r['end'])
            near(sum(D(x['gain']) for x in places),r['gain'])
            for k,t in enumerate(places,1):
                mark=one(rows['Register'],year=y,rank=k)
                need(t['ticker']==mark['ticker'] and mark['published']<mark['start']<mark['end'],'ranking')
            cut=one(rows['Withhold'],rule='three',cost=cost,year=y)
            need(bool(cut['end'])==(y not in (2018,2024)),'gap')
            out.append(dict(year=y,balance=cents(r['end']),start=cents(r['open']),change=cents(r['gain']),
                stocks=[[t['ticker'],cents(t['gain'])] for t in places],issue=cut['disputed'],
                index=cents(one(rows['Hold'],year=y,cost=cost)['end'])))
            prev=D(r['end'])
        near(prev,s['end'])
        need([r['year'] for r in out if r['change']>=4800000]==s['carry']['hits']==[2020,2024,2025],'hits')
        strategies={}
        for policy in ('available','surplus'):
            j=s[policy]
            mn=pick(rows['Months'],rule='three',cost=cost,policy=policy)
            bills=pick(rows['Bills'],rule='three',cost=cost,policy=policy)
            need(len(mn)==60 and len(bills)==5,'spending')
            yr=[]
            carry=D(j['savings'])
            need(cents(carry)==out[4]['balance'],'transition')
            for y in range(2021,2026):
                l=one(bills,year=y)
                near(carry,l['open'])
                near(carry-D(l['paid']),l['investable'])
                if policy=='surplus':
                    need(D(l['paid'])<=max(carry-40000,0),'overspend')
                mo=[one(mn,month=f'{y}-{m:02d}') for m in range(1,13)]
                vals=[cents(k['paid']) for k in mo]
                need(all(v in (0,400000) for v in vals) and all(cents(k['due'])==400000 for k in mo),'reserve')
                need(vals==sorted(vals,reverse=True) and sum(vals)==cents(l['paid'])==int(l['count'])*400000,'calendar')
                carry=D(l['end'])
                yr.append(dict(year=y,num=int(l['count']),paid=cents(l['paid']),balance=cents(carry),
                    growth=cents(carry-D(l['investable'])),left=cents(l['investable'])))
            near(carry,j['end'])
            n=sum(m['num'] for m in yr)
            miss=min(x['month'] for x in mn if not cents(x['paid']))
            need(n==j['count'] and n*400000==cents(j['paid']) and miss==j['first_miss'] and not j['success'],'miss')
            strategies[policy]=dict(months=n,first=miss,years=yr,paid=cents(j['paid']),end=cents(carry),
                growth=cents(carry+D(j['paid'])-D(j['savings'])),used=cents(D(j['savings'])-carry))
        panels=[]
        for r in control['controls'][cost]:
            test=reviewer['results'][f"{cost} {r['start']}-{r['finish']}"]
            need(test['top']==r['top'] and r['fixed_place']==1+test['fixed']['above'],'rank')
            panels.append(dict(span=f"{r['start']}–{str(r['finish'])[-2:]}",place=r['fixed_place'],
                top=cents(r['top']),middle=cents(r['fixed_middle']),median=cents(r['median']),
                below=r['others']['below'],n=r['positions'],goal=r['target']*100))
        need(panels[-1]['top']==out[-1]['balance'] and [r['place'] for r in panels]==[6,2,4],'panels')
        omit={x:cents(one(rows['EachIssuer'],rule='three',cost=cost,omitted=x)['end']) for x in ['AMD','NVDA']}
        pack[cost]=dict(bills=strategies,years=out,panels=panels,omit=omit,average=cents(s['mean_monthly_gain']),
            end=cents(s['end']),limit=c['monthly_cents_confirmed']['three/'+cost],
            best=cents(D(40000)+D(s['fresh']['best_gain'])),fees=cents(s['carry']['fees']))
    return pack
if __name__=='__main__':Report(HERE,'Status',data).run(sys.argv[1:])
