"""An offline viewer for the already sealed monthly challenge."""
from pathlib import Path
from decimal import Decimal as D, ROUND_HALF_UP
from datetime import date
import csv,io,itertools,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'explore'))
from package import need,Report

def cents(t):
    return int((D(t)*100).quantize(D(1),rounding=ROUND_HALF_UP))
def near(a,b):need(abs(a-b)<D('1e-8'),(a,b))
def yn(ok):return 'True' if ok else 'False'
def file(p,d,src):
    return list(csv.DictReader(io.StringIO(p.read(d+src).decode('utf-8-sig'))))
def data(p):
    p.read(HERE/'Plan.md')
    d='teams/bill_buffer_followup/'
    grip=p.obj(d+'Receipt.json','f2abcb6624a1c4b1e5e7d2216d1064bdee01fa4e14f20ed420fdb8d5b3c0d2dd')
    p.read(d+'Plan.md','cc5b2a478852f331833826445a44e7ea4ac840cc19b3bf2db77007084fd1aca1')
    for src,hashcode in grip['files'].items():p.read(d+src,hashcode)
    months=file(p,d,'Months.csv')
    cases=file(p,d,'Cases.csv')
    series={}
    summaries={}
    need(len(months)==2880 and len(cases)==32,'coverage')
    schedule=list(itertools.product(['2021','2022'],['none','AMD'],['standard','high'],['DD','JJ','DJ','JD']))
    for first,roster,cost,timing in schedule:
        if first=='2021' and timing in ('DJ','JD'):continue
        k='/'.join((first,roster,cost,timing))
        rows=[q for q in months if q['case']==k]
        need(len(rows)==120,k)
        schedule_id=[]
        previous=D(40000)
        for j,r in enumerate(rows):
            day=date.fromisoformat(r['day'])
            need((day.year,day.month)==(2016+j//12,1+j%12),'calendar')
            spend=day.year>=int(first)
            need(r['spending']==str(int(spend)),'phase')
            price=D(r['net'])
            cash=D(r['cash_before_bill'])
            due=D(r['due'])
            fee=D(r['reserved_exit_fee'])
            held=D(r['gross_holding'])
            claims=D(r['claims'])
            paid=D(r['paid'])
            need(min(price,cash,due,claims,held,fee)>=0,'negative')
            need(paid==(4000 if spend and cash>=4000 else 0),'payment')
            near(cash-paid,D(r['cash']))
            near(price,held-fee+cash-paid+claims+due)
            near(price+paid-previous,D(r['gain']))
            need((due>0 and r['settlement']>r['day']) or (due==0 and not r['settlement']),'sale chronology')
            schedule_id.append([r['day'],cents(price),cents(r['gain']),cents(cash),cents(paid),cents(due),cents(claims),r['settlement']])
            previous=price
        series[k]=schedule_id
        off=(int(first)-2016)*12
        for last in (['2024','2025'] if first=='2021' else ['2025']):
            key=k+'/'+last
            r,=[x for x in cases if x['case']==k and x['end_year']==last]
            span=(int(last)-int(first)+1)*12
            before=D(rows[off-1]['net'])
            due_rows=rows[off:off+span]
            final=D(due_rows[-1]['net'])
            paid=sum(D(z['paid'])for z in due_rows)
            failed=[u['day'] for u in due_rows if not D(u['paid'])]
            income=sum(D(z['gain'])for z in due_rows)
            near(income,final+paid-before)
            loss=sum(D(z['gain'])<0 for z in due_rows)
            liquid=D(due_rows[-1]['cash'])
            sale=D(due_rows[-1]['due'])
            unpaid=D(due_rows[-1]['claims'])
            near(final,liquid+sale+unpaid)
            for name,v in [('savings',before),('end',final),('closing_cash',liquid),
                       ('pending_sales',sale),('final_claims',unpaid),('savings_change',final-before),
                       ('lowest_net',min(D(x['net'])for x in due_rows)),('paid',paid),
                       ('net_earned_during_spending',income),('worst_gain',min(D(x['gain']) for x in due_rows))]:
                need(cents(r[name])==cents(v),(key,name,r[name],v))
            need(loss==int(r['losing_months']) and yn(final>=before)==r['savings_restored'],'recovery')
            need((failed[0] if failed else '')==r['first_missed'] and len(failed)==int(r['misses']),'miss')
            need(span-len(failed)==int(r['bills'])==paid//4000 and span==int(r['deadline_count']),'months')
            ok=not failed and final>=before
            need(yn(ok)==r['all_paid_and_restored'],'test')
            summaries[key]=dict(start=off,n=span,end=cents(final),before=cents(before),paid=cents(paid),count=span-len(failed),
                growth=cents(income),first=r['first_missed'],lo=cents(r['lowest_net']),loss=loss,worst=cents(r['worst_gain']),
                delta=cents(final-before),ok=ok,liquid=cents(liquid),sale=cents(sale),claims=cents(unpaid),
                fees=cents(r['fees']),pending=cents(sale+unpaid))
    need(len(summaries)==32 and len(series)==24,'selections')
    need({k for k,r in summaries.items() if r['ok']}=={f'2022/none/{c}/DD/2025' for c in ['standard','high']},'only pass')
    return dict(s=series,r=summaries)
if __name__=='__main__':Report(HERE,'IncomeCheck',data).run(sys.argv[1:])
