"""Rebuild the panel arithmetically from the cyclic residue contract.
No calls to the designer's generator or event processing.
"""
from fractions import Fraction as F
import csv,hashlib,io,json,sys,pathlib,collections
from study import save,verify,digest,encode,check,HERE

DIR=HERE/'adversary'/'v2'
# n permanent copies of A, n of B, only winning IDs, unknowns kept,
# exclude parent A0. True outcomes given by the first r residues.
CASES={
 'untouched':(1,1,False,False,False),
 'cleaned':(1,1,False,False,False),
 'strict_event_only':(1,1,False,False,False),
 'strict_receipt_inclusive_event':(1,1,False,False,False),
 'repeat_current':(5,1,False,False,False),
 'repeat_stale':(10,1,False,False,False),
 'leak':(1,1,True,False,False),
 'missing':(1,1,False,True,False),
 'copies_missing':(10,1,False,True,False),
 'copies_missing_leak':(10,1,True,True,False),
 'planted':(1,0,False,False,False),
 'planted_missing':(1,0,False,True,False),
 'planted_omit':(1,0,False,False,True),
}
def rebuild(i,case):
    ca,cb,leak,hide,omit=CASES[case]
    copies=[]
    winners=0
    withheld=0
    parents=0
    # Reverse the generating congruence. Each residue has a unique parent.
    for fam,reps,win_range,miss_range in (
        ('A',ca,range(8),range(9,10)),
        ('B',cb,range(2),range(6,10))):
        if not reps: continue
        for r in (win_range if leak else range(10)):
            parent=fam+str((r-i-2)%10)
            if parent=='A0' and omit:continue
            parents+=1
            copies.extend([parent]*reps)
            winners+=reps*(r in win_range)
            withheld+=reps*(hide and r in miss_range)
    n=len(copies)
    # All omitted outcomes are negative by construction.
    gross=400*winners-200*n
    return digest(encode(sorted(copies))),dict(attempts=n,parent_minutes=parents,
        priced=n-withheld,missing=withheld,wins=winners,losses=n-winners-withheld,
        visible_bp_sum=gross+200*withheld,truth_bp_sum=gross)

def checkone(q,msg):
    if not q:raise ArithmeticError(msg)
def run(pin):
    verify(pin)
    supplies={n:(DIR/n).read_bytes()for n in ('Minutes.csv','Results.json','Receipt.json','Plan.md')}
    check(digest(supplies['Receipt.json'])=='875c6b0e0c843f3da47a9702825981ecc12a5e03467abdae9e9d3e5fffbf9095','receipt')
    checks=0
    rows=list(csv.DictReader(io.StringIO(supplies['Minutes.csv'].decode('ascii'))))
    expected={(i,c)for i in range(120)for c in CASES}
    sums={k:collections.Counter()for k in CASES}
    for row in rows:
        i=int(row['minute'])
        c=row['case']
        expected.remove((i,c))
        ids,vals=rebuild(i,c)
        checkone(ids==row['ids_sha256'],(i,c,'parent'))
        checkone(946684810+60*i==int(row['second']),(i,c,'clock'))
        for k,v in vals.items():checkone(v==int(row[k]),(i,c,k))
        sums[c].update(vals)
        checks+=len(vals)+2
    check(not expected,'gaps')
    truth=json.loads(supplies['Results.json'])
    check(truth['synthetic']and truth['omitted_parent']=='A0'and set(truth['cases'])==set(CASES)
      and truth['minutes_csv_sha256']==digest(supplies['Minutes.csv']),'identity')
    table=[]
    for c,s in sums.items():
        ref=truth['cases'][c]
        for k,v in s.items():checkone(ref[k]==v,(c,k))
        n=s['attempts']
        m=s['missing']
        w=s['wins']
        check(F(ref['coverage'])==F(n-m,n),'coverage')
        check(ref['admissible_counterfactual']==(c in ('untouched','cleaned','planted','planted_omit')),'admission')
        checks+=len(s)+2
        for fee in (40,100):
            short=F(400*w,n-m)-200-fee
            long=F(400*w,n)-200-fee
            upper=long+F(400*m,n)
            metrics=ref['charges'][str(fee)]
            for k,v in [('truth',long),('lower',long),('upper',upper),('visible',short),
              ('full_known_only',None if m else short)]:
                checkone(metrics[k]is None if v is None else F(metrics[k])==v,(k,v,c,fee))
                checks+=1
            table.append(dict(case=c,cost=fee,attempts=n,missing=m,visible=float(short),truth=float(long),upper=float(upper)))
    out=dict(inputs={k:digest(v)for k,v in supplies.items()},checked_measurements=checks,
             protocol=pin,rows=len(rows),cases=len(CASES),recalculation=table)
    print(checks,'checks',save('AdversaryAgreement.json',encode(out)))
if __name__=='__main__':
    run(sys.argv[1])
