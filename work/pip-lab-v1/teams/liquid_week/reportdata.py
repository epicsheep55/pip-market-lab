"""Recompute monthly and yearly accounting from the event ledgers, including prior carried gains."""
import csv,sys,json,io
from pathlib import Path
from itertools import groupby
from collections import defaultdict,Counter
sys.path.insert(0,str(Path(__file__).resolve().parent))
from market import require,ROOT,load_blob,digest,START,DOLLAR,TARGET
from replay import emit,objects,enc
PIN='6779df5e027a27745a4ca7ecaf6e566d2b6ccd4ee72488f39c1268cbdf3778c5'
def rows(name):
    b=load_blob(ROOT/'Receipt.json')
    require(digest(b)==PIN,'score receipt')
    f=load_blob(ROOT/name)
    require(digest(f)==json.loads(b)['files'][name],name)
    return list(csv.DictReader(io.StringIO(f.decode('ascii'))))

def calculate():
    months=rows('Monthly.csv')
    contribution=defaultdict(Counter)
    sold=defaultdict(list)
    for t in rows('Sales.csv'):
        sold[t['case'],t['sold'][:7]].append(t)
        contribution[(t['case'],t['sold'][:7])][t['name']]+=int(t['credit'])-int(t['debit'])
    days={(q['case'],q['day'][:7]):q for q in rows('Daily.csv')}
    bridge=[]
    years=[]
    for case,records in groupby(months,key=lambda r:r['case']):
        prior=START
        prev_settled=START
        prev_open=0
        all_m=[]
        for row in records:
            month=row['month']
            key=case,month
            d=days[key]
            marked=int(d['marked'])
            cash=int(d['cash']);carry=int(d['open_debit'])
            settled=cash+carry
            net=sum(contribution[key].values())
            change=marked-prior+int(d['paid'])
            open_gain=marked-settled
            require(net==settled-prev_settled+int(d['paid']),'closed net')
            require(net+open_gain-prev_open==change,'monthly bridge')
            require(int(row['net'])==net and int(row['marked_net'])==change,'reported net')
            require(int(d['paid'])==int(row['paid'])and int(row['sales'])==len(sold[key]),'events')
            bridge.append(dict(case=case,month=month,opening_value=prior,opening_unrealized=prev_open,
                opening_settled=prev_settled,realized=net,ending_unrealized=open_gain,
                change_in_value=change,paid=int(d['paid']),end_value=marked,end_cash=cash,end_settled=settled))
            all_m.append(bridge[-1])
            prior=marked
            prev_settled=settled
            prev_open=open_gain
        for year,records in groupby(all_m,key=lambda r:r['month'][:4]):
            data=list(records)
            n=sum(r['realized']for r in data)
            p=sum(r['paid']for r in data)
            value=sum(r['change_in_value']for r in data)
            require(n==data[-1]['end_settled']-data[0]['opening_settled']+p,'calendar net')
            require(value==data[-1]['end_value']-data[0]['opening_value']+p,'calendar value')
            years.append(dict(case=case,year=year,months=len(data),realized=n,change_in_value=value,paid=p,
                              end_cash=data[-1]['end_cash'],end_settled=data[-1]['end_settled'],
                              end_value=data[-1]['end_value'],loss_months=sum(t['realized']<0 for t in data),
                              total_target=TARGET*len(data),full_payouts=sum(t['paid']==TARGET for t in data)))
        require(settled==marked==cash and prev_open==0,'residual lot')
    return bridge,years

def publish(save):
    bridge,years=calculate()
    files={k:emit(k,objects(a),save)for k,a in [('Bridge.csv',bridge),('Calendar.csv',years)]}
    print('Bridge.json',emit('Bridge.json',enc(dict(original=PIN,script=digest(load_blob(Path(__file__).resolve())),
                                                     files=files,months=len(bridge),years=len(years))),save))
if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1]in ('save','check'),'save/check')
    publish(sys.argv[1]=='save')
