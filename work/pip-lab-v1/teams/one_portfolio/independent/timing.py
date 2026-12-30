"""Separate recognition, marked change, attribution and the cash-release checkpoint."""
from pathlib import Path
import sys,json
from decimal import Decimal as D
import datetime
from collections import defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent))
from source import us_days
from cross import ROOT, PIN, h, read, check, equal, table, output, FLOOR, TARGET
CROSS='987e88a9e0cf5199a2b7ad3569a1e1d14e30d865af4d51597a1ee8c4fbe40929'

def release_calendar(ms):
    dates=us_days()
    rows=[]
    for i,item in enumerate(ms):
        nxt=ms[i+1]['month'] if i+1<len(ms) else ''
        paid=item['due']
        cash_date=[str(d) for d in dates if str(d).startswith(nxt)][4] if nxt else 'after settlement'
        booked=item['realized']-(ms[i-1]['realized'] if i else D(0))
        rows.append(dict(policy=item['policy'],mode=item['mode'],month=item['month'],growth=item['change'],
                    recognized=booked,positive_both=int(item['change']>=TARGET and booked>=TARGET),
                    cash_release_check=cash_date if paid>0 else '',earned_payment=paid,paid_through_mark=item['paid'],
                    liquidation_equity=item['liquid'],economic_value=item['economic']))
    return rows

def compare(save):
    p=(ROOT/'Receipt.json').read_bytes()
    q=(ROOT/'CrossCheck.json').read_bytes()
    check(h(p)==PIN and h(q)==CROSS)
    check(h((ROOT/'Checks.csv').read_bytes())==json.loads(q)['checksum'])
    src=json.loads(p)
    clocks=[]
    study=defaultdict(list)
    for key,m in read('Months.csv',src):
        case,pol,cost,mode=key
        if case=='Long' and cost=='Base' and pol in ('Gate','Mix','Index'):
            study[pol,mode].append(m)
    years=[]
    for (pol,mode),months in study.items():
        check(len(months)==78)
        detail=release_calendar(months)
        clocks.extend(detail)
        equal(sum(t['earned_payment'] for t in detail),months[-1]['paid'])
        equal(sum(t['growth'] for t in detail),months[-1]['economic']-FLOOR)
        equal(sum(t['recognized'] for t in detail),months[-1]['economic']-FLOOR)
        for i in range(67):
            span=detail[i:i+12]
            opening=detail[i-1]['economic_value'] if i else FLOOR
            growth=span[-1]['economic_value']-opening
            earned=sum(m['earned_payment'] for m in span)
            released=sum(m['earned_payment'] for m in detail if span[0]['month']<=m['cash_release_check'][:7]<=span[-1]['month'])
            years.append(dict(policy=pol,mode=mode,start=span[0]['month'],last=span[-1]['month'],opening=opening,
                growth=growth,recognized=sum(t['recognized'] for t in span),earned=earned,dated_release= released,
                settled_unknown=detail[-1]['earned_payment'] if i==66 else D(0),full=int(growth>=TARGET*12)))
        gates=[m for m in years if m['policy']==pol and m['mode']==mode]
        best=max(gates,key=lambda r:r['growth'])
        worst=min(gates,key=lambda r:r['growth'])
        print(pol,mode,'hits',sum(r['full'] for r in gates),'best',best['start'],round(best['growth'],2),'low',worst['start'],round(worst['growth'],2))
        print('first12, first16, last6',*(round(x,2) for x in (gates[0]['growth'],detail[15]['economic_value']-FLOOR,sum(r['growth'] for r in detail[-6:]))))
        if mode=='Draw':
            print('Payouts',sum(t['earned_payment']>0 for t in detail),[(r['month'],r['cash_release_check'])for r in detail if r['earned_payment']==TARGET])
        if mode=='Keep':
            print('peak, trough',[(r['month'],round(r['growth'],2))for r in [max(detail,key=lambda r:r['growth']),min(detail,key=lambda r:r['growth'])]])
    x={'receipt':PIN,'recheck':CROSS,'code':h(Path(__file__).read_bytes()),
        'calendar':table('PaymentDates.csv',clocks,save),'months':len(clocks),
        'rolling':table('Rolling.csv',years,save),'years':len(years)}
    print(output('Calendar.json',(json.dumps(x,sort_keys=True,indent=2)+'\n').encode('ascii'),save))
if __name__=='__main__':
    check(sys.argv[1:]in (['save'],['verify']))
    compare(sys.argv[1]=='save')
