"""Independent file agreement. Offline only."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import HERE,read,check,sha
from model import M_HEADER,O_HEADER,D,Z
from study import stable,encode
import csv,io,json
SCORE='490c70cb54591714e7699e06b7f1a757d528c1848621ee9733086a78dab30481'
OTHER='bd46354ff310828e62b2f9fad2bb82da2e3efd848b147e8365e96fb62b87f06b'
REVIEW=HERE/'independent'
def compare():
    a=json.loads(read(HERE/'Score.json',SCORE))
    b=json.loads(read(REVIEW/'Receipt.json',OTHER))
    check(a['independent_hash']==b['seal']and a['source']['stock']==b['equity']and a['source']['source']==b['crypto'],'same files')
    check(not b['errors'] and a['scenarios']==b['cases']==252 and a['events']==b['orders']==8970 and a['months']==b['months']==6384,'same coverage')
    report={'score_sha':SCORE,'independent_sha':OTHER,'code':sha(read(HERE/'agreement.py'))}
    for f,h,k in [('Months.csv',M_HEADER,5),('Orders.csv',O_HEADER,7)]:
        theirs=csv.reader(io.StringIO(read(REVIEW/f,b['results'][f]).decode('ascii')))
        ours=csv.reader(io.StringIO(read(HERE/f,a['files'][f]).decode('ascii')))
        check(next(theirs)==h==next(ours),'headers')
        exact={'gate','buys','sales','closures','refused','units','date','asset','phase','span','policy','cost','mode','month'}
        locked={j for j,c in enumerate(h)if c in exact}
        refs={}
        for row in theirs:
            x=tuple(row[:k])
            check(len(row)==len(h)and x not in refs,'duplicate reviewer key')
            refs[x]=row[k:]
        matched=len(refs)
        delta=Z
        for row in ours:
            x=tuple(row[:k])
            check(len(row)==len(h)and x in refs,'new key '+str(x))
            for j,(v,w) in enumerate(zip(row[k:],refs.pop(x),strict=True),start=k):
                if j in locked:
                    ok=(D(v)==D(w))if h[j]=='units'else(v==w)
                else:
                    d=abs(D(v)-D(w))
                    ok=d<=D('1e-8')
                    delta=max(delta,d)
                check(ok,f'{x} {h[j]} {v} {w}')
        check(not refs,'missing key')
        report[f]=dict(matched_rows=matched,matched_fields=matched*len(h),max_dollar_difference=str(delta),differences=0)
    print(stable(HERE/'Agreement.json',encode(report)),report['Months.csv'],report['Orders.csv'])
if __name__=='__main__':compare()
