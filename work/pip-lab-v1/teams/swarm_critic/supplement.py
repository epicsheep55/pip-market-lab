"""Verify both post-study challenges against simple counts and proportions."""
import csv,io,sys,pathlib,json,math
from fractions import Fraction as F
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from study import HERE,digest,check,save,encode

FILES=['Checks.md','supplement.py','math/TagPrecision.csv','math/Extension.md',
       'adversary/Contrast.md','adversary/ContrastResults.json']
def sources():
    return {k:digest((HERE/k).read_bytes())for k in FILES}

def noisy(raw):
    rows=list(csv.DictReader(io.StringIO(raw)))
    pending={(n,e,c)for n in [1000,10000]for e in (0,F(1,10000),F(1,1000),F(1,100))for c in [40,100]}
    count=0
    for row in rows:
        n,e,c=int(row['unique']),F(row['false_positive_rate']),int(row['cost_bp'])
        pending.remove((n,e,c))
        true=n*F(9,10000)
        false=n*F(999,1000)*e
        positive=true+false
        hit=true/positive
        chance=-math.expm1(n*math.log1p(-float(positive/n)))
        conditional=(true*(80-c)-false*c)/positive
        for field,val in [('expected_true',true),('expected_false',false),('precision',hit),('any_flag',chance),
         ('net_bp_if_acting',conditional),('net_bp_across_decisions',float(conditional)*chance)]:
            check(abs(float(row[field])-float(val))<1e-11,(row,field))
            count+=1
    check(not pending,'missing noisy control')
    return count

def contrasts(obj):
    levels=(1,2,5,10,50)
    cases={g+':'+str(k)for g in ('A','B','AB') for k in levels}
    cases.update(k+':'+str(x)for k in ('arrival','event','both')for x in (-1,0))
    cases.update(('wins','losses','even'))
    check(cases==set(obj),'missing challenge')
    total=0
    for name,q in obj.items():
        A=B=1
        could_leak=(name=='event:-1')
        drop_good=600 if name=='wins'else (300 if name=='even' else 0)
        drop_bad=600 if name=='losses'else (300 if name=='even' else 0)
        if name[0]in 'AB':
            g,s=name.split(':')
            if 'A'in g:A=int(s)
            if 'B'in g:B=int(s)
        wins=(A*960+B*240)
        losses=(A*240+B*960)if not could_leak else 0
        n=wins+losses
        u=wins-drop_good
        v=losses-drop_bad
        lost=drop_good+drop_bad
        totals=dict(attempts=n,parent_minutes=1200 if could_leak else 2400,priced=u+v,missing=lost,
                  wins=u,losses=v,visible_bp_sum=(u-v)*200,truth_bp_sum=(wins-losses)*200)
        for key,value in totals.items():
            check(q[key]==value,(name,key,value))
            total+=1
        check(F(q['coverage'])==F(u+v,n),'coverage')
        total+=1
        for c in (40,100):
            val=q['charges'][str(c)]
            outcomes=[('truth',wins,n),('visible',u,u+v),('lower',u,n),('upper',u+lost,n)]
            for m,w,full in outcomes:
                check(F(val[m])==F(w*400,full)-200-c,(name,c,m))
                total+=1
            check(val['full_known_only']==(None if lost else val['truth']),'admission')
            total+=1
    return total

def measure():
    # Conditional on the classifier's illustrative recall and base rate,
    # break-even at 40 bp corresponds to one false per genuine alert.
    f=F(9,10000)/F(999,1000)
    n=math.floor(math.log(.05)/math.log1p(-float(f)))+1
    check(F(1)-f>0 and (1-f)**n<F(1,20)<=(1-f)**(n-1),'first sample')
    check(80<100,'cost')
    return dict(known_recall=.90,true_prevalence=.001,cost=40,false_alarm_boundary=str(f),
        minimum_clean_independent_negatives=n,zero_in_100_upper_onesided95=1-.05**.01,
        chance_of_no_errors_at_boundary_before=(1-float(f))**(n-1),
        chance_of_no_errors_at_boundary_after=(1-float(f))**n)

if __name__=='__main__':
    cmd,*args=sys.argv[1:]
    if cmd=='freeze'and not args:
        print(save('ExtraInputs.json',encode(sources())))
    elif cmd=='check'and len(args)==1:
        recorded=(HERE/'ExtraInputs.json').read_bytes()
        check(digest(recorded)==args[0]and recorded==encode(sources()),'pin')
        result={'noisy_tag_cells':noisy((HERE/'math/TagPrecision.csv').read_text()),
                'contrast_cells':contrasts(json.loads((HERE/'adversary/ContrastResults.json').read_bytes())['cases']),
                'teaching_example':measure(),'inputs':args[0]}
        print(result)
        print(save('ExtraChecked.json',encode(result)))
    else:raise SystemExit('stage')
