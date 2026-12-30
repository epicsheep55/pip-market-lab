"""Post-score diagnostic only, using reconciled monthly ledgers. No parameter changes."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HERE,raw,sha,json,check,encode,report
from fractions import Fraction as Q
from replay import INITIAL,M,pack
from collections import defaultdict
import io,csv
P='3dd0931069b1f203ded248306c958e94256d58f8ba2057eb534d4f36f189be29'
r=raw(HERE/'Run.json')
check(sha(r)==P,'receipt drift')
fp=raw(HERE/'Monthly.csv')
check(sha(fp)==json.loads(r)['outputs']['Monthly.csv'],'monthly drift')
groups=defaultdict(list)
for x in csv.DictReader(io.StringIO(fp.decode('ascii'))):
    groups[x['case']].append(x)

def periods(rows):
    # Track closed earnings, market value changes plus payouts, and paid cash separately.
    base=INITIAL
    result=[]
    settled=INITIAL
    for r in rows:
        net=int(r['net'])
        paid=int(r['paid'])
        money=int(r['free'])+int(r['open'])
        check(money==settled+net-paid,'money identity')
        value=int(r['marked'])
        change=value-base+paid
        check(change==net-(base-settled)+(value-money),'profit bridge')
        result.append((r['month'],net,change,paid,money,value))
        base=value
        settled=money
    return result

def window(group):
    rows=periods(group)
    target_month=4000*M
    target_year=12*target_month
    out=[]
    for j in range(len(rows)-11):
        segment=rows[j:j+12]
        realized=sum(m[1]for m in segment)
        changed=sum(m[2]for m in segment)
        paid=sum(m[3]for m in segment)
        cross=sum(min(m[1],m[2])>=target_month for m in segment)
        before=rows[j-1][4] if j>0 else INITIAL
        prior=rows[j-1][5] if j>0 else INITIAL
        check(realized+before==segment[-1][4]+paid,'rolling closed')
        check(changed+prior==segment[-1][5]+paid,'rolling marked')
        out.append([segment[0][0],segment[-1][0],before,prior,realized,changed,paid,cross])
    months={key:[m[0] for m in rows if m[i]>=target_month]
           for key,i in [('closed',1),('marked',2),('paid',3)]}
    months['both']=sorted(set(months['closed']) & set(months['marked']))
    months['funded_and_paid']=sorted(set(months['both']) & set(months['paid']))
    stats={'months':months,'n':len(rows),'sliding_years':len(out)}
    for k,i in [('closed',4),('marked',5),('paid',6)]:
        hi=max(out,key=lambda row:row[i])
        lo=min(out,key=lambda row:row[i])
        stats[k]={'best':[hi[0],hi[1],hi[i]],'worst':[lo[0],lo[1],lo[i]],'at_goal':sum(row[i]>=target_year for row in out)}
    return stats,out
diagnostic={}
frames=[]
for key,g in groups.items():
    stats,rows=window(g)
    diagnostic[key]=stats
    frames.extend([[key,*r]for r in rows])
    if key.endswith('/liquid') or key.endswith('/pay'):
        print(key,len(rows),stats['months']['both'],stats['closed'],stats['marked'])
output=pack('case,start,end,start_settled,start_mark,closed_profit,value_growth,paid,both_months',frames)
p=report('Rolling.csv',output)
print(report('Rolling.json',encode(dict(code=sha(raw(HERE/'rolling.py')),inputs=P,table=p,lines=len(frames),results=diagnostic))))
