"""Compare already sealed cyclic schedules. All amounts are integer millionths."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import raw,report,encode,sha,HERE,check
from fractions import Fraction as Q
import csv,io,json
def read(data):
    f=csv.reader(io.StringIO(data.decode('ascii')))
    check(next(f)==['bp','offset','state','sales','cost','net','day','name','reason'],'columns')
    schedules={}
    for row in f:
        key=(int(row[0]),int(row[1]))
        check(len(row)==9 and key not in schedules,'duplicate')
        if row[2]=='complete':
            check(row[6:]==['']*3 and int(row[3])>=0 and int(row[4])>=0,'complete')
            int(row[5])
        else:
            check(row[2]=='blocked' and row[3:6]==['']*3 and all(row[6:]),'blocked')
        schedules[key]=row
    check(set(schedules)=={(b,k) for b in (20,50) for k in range(152)},'grid')
    return schedules
def prove(own,other):
    sealed=raw(HERE/'TimingResult.json')
    check(sha(sealed)==own,'own token')
    rec=json.loads(sealed)
    incoming=raw(HERE.parent/'Timing.csv')
    data=raw(HERE/'Timing.csv')
    check(sha(data)==rec['data'] and sha(incoming)==other,'outputs')
    check(sha(raw(HERE/'TimingSeal.json'))==rec['own'] and sha(raw(HERE.parent/'TimingSeal.json'))==rec['lead'],'timing rules')
    a,b=read(data),read(incoming)
    check(a==b,'discrepancy')
    totals={}
    for cost in (20,50):
        net=[int(a[cost,k][5]) for k in range(1,152) if a[cost,k][2]=='complete']
        base=rec['summary'][str(cost)]
        check(base['original']==int(a[cost,0][5]),'zero offset')
        midpoint=sorted(net)
        n=len(net)
        check(n==base['complete'] and 151-n==base['blocked'],'completion')
        check(not n or 2*Q(base['median_micro'])==midpoint[(n-1)//2]+midpoint[n//2],'median')
        check(sum(x>=base['original'] for x in net)==base['at_least_matched'],'better')
        check(sum(x>base['all_weeks'] for x in net)==base['beat_all'],'all weeks')
        totals[str(cost)]={**base,'positive':sum(x>0 for x in net)}
    lead=raw(HERE.parent/'Timing.json')
    check(sha(lead)=='d927c301f78d2cf36ba82906544494fe7dc84bc0d131bbba65fb955b5b185f03','lead receipt')
    foot=json.loads(lead)
    check(foot['peer_pin']==rec['own'] and foot['lead']==rec['lead'] and foot['table']==other,'lead bindings')
    check([v['bp'] for v in foot['results']]==[20,50],'rates')
    for t in foot['results']:
        e=totals[str(t['bp'])]
        check(e==dict(original=t['original'],all_weeks=t['allweeks'],median_micro=str(t['median_micro']),
            positive=t['profitable'],at_least_matched=t['at_least_original'],beat_all=t['beat_all'],
            complete=t['assessed'],blocked=t['blocked']),'timing report')
    print(report('TimingAgreement.json',encode(dict(checker=sha(raw(HERE/'timing_compare.py')),own=own,
            lead=other,release=sha(lead),rows=len(a),fields=len(a)*9,errors=0,comparison=totals))),totals)
if __name__=='__main__':
    prove(*sys.argv[1:])
