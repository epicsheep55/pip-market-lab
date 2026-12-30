"""Separate calculations from the static public study inputs."""
from fractions import Fraction
import json
from barriers import *
def external_check(report):
    count=0
    for key in TOKENS:
        known=[v for v in report['records'] if v['label'].startswith(key+'-')]
        check(known)
        md={r['record']['assets'][key]['supply'] for r in known if r['matched']}
        check(len(md)==1)
        supply=md.pop()
        r=strict(prior(RISK/(key+'.json')))
        check(supply==r['token']['supply'] and r['tokenProgram']==SPL)
        rows=r['topHolders'];check(len(rows)==20)
        check(len({row['address']for row in rows})==20)
        owners=Counter()
        for row in rows:
            check(address(row['address'])and address(row['owner']))
            amount=row['amount']
            check(type(amount)is int and 0<amount<=supply)
            check(math.isclose(amount*100/supply,row['pct'],abs_tol=1e-9,rel_tol=1e-9),'raw holding percentage')
            owners[row['owner']]+=amount
            count+=1
        check(10<=len(owners)<=20 and owners.total()<=supply)
        top10=sum(qty for k,qty in owners.most_common(10))
        pct_t=Fraction(top10*100,supply)
        pct_o=Fraction(max(owners.values())*100,supply)
        for record in known:
            q=record['supplement']
            check(math.isclose(q['top10'],float(pct_t),abs_tol=1e-8) and math.isclose(q['largest'],float(pct_o),abs_tol=1e-8))
            check(q['distribution']==(pct_t<=40 and pct_o<=10))
            check(q['lock']is not True and record['listed_depth']==(record['tvl']>=25000))
            count+=4
        del r,rows
    return count
if __name__=='__main__':
    trial=compare()
    print('holder and pool checks',external_check(trial))
