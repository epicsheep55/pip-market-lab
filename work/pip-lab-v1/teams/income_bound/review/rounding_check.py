"""Independent post-score review of the binary64 allowance. Inputs are the original calendars."""
from datetime import datetime,UTC
from hashlib import sha256
from itertools import product
from fractions import Fraction as Q
import json
from pathlib import Path
import sys

here=Path(__file__).resolve().parent
lead=here.parent
teams=lead.parent
micro=10**6
months=[f'2025-{m:02d}' for m in range(8,13)]+[f'2026-{m:02d}' for m in range(1,12)]


def read(path):
    return json.loads(path.read_bytes())


def h(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path,value):
    data=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as out:
            out.write(data)
    assert path.read_bytes()==data
    print(path.name,h(path))
    return h(path)


def inputs():
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.dont_write_bytecode
    assert h(here/'Seal.json')=='976ce3993e8d17da4a4b0447fcc17c237efe331e962ca15f7f888974057e533e'
    assert h(here/'Independent.json')=='714702a620d7e2edb7a775e10c985eff0f7b64297ac6b53e967cc5bfa12305db'
    for name,pin in read(here/'Seal.json')['sources'].items():
        assert h(teams/name)==pin
    guard=read(lead/'GuardSeal.json')
    original=h(lead/'Receipt.json')
    assert original==read(here/'ComparisonInputs.json')['lead']
    assert guard['frozen']==dict(code=h(lead/'guard.py'),original_receipt=original)
    check=read(lead/'Rounding.json')
    assert check['guard']==h(lead/'GuardSeal.json') and check['original']==original
    assert check['added_per_sale_micro']==1
    return save(here/'RoundingInputs.json',dict(independent_seal=h(here/'Seal.json'),
                code=h(here/'rounding_check.py'),guard=check['guard'],result=h(lead/'Rounding.json'),
                independent=h(here/'Independent.json'),original=original))


def solution(lock):
    assert sys.float_info.radix==2 and sys.float_info.rounds==1 and sys.float_info.mant_dig==53
    multiplier_error=abs(Q((1-.002)**2)-Q(249001,250000))
    assert multiplier_error<=Q(1,10**15)
    max_principal=10**10
    # A whole ULP at 2^36 is conservative for every smaller positive product here.
    ulp=Q(1,65536)
    assert (max_principal+ulp)*4+ulp<2**36
    per=4*(max_principal*multiplier_error+ulp)+ulp
    guard=read(lead/'Rounding.json')
    assert per<Q(guard['per_sale_error_lt_micro'])<1
    original=read(here/'Independent.json')
    calendars={}
    calendars['Adaptive']=[(r['sale'],r['ratio_hex']) for r in read(teams/'scale_question/Original.json')]
    calendars['Adaptive']+=[(r[3],r[5]) for r in read(teams/'later_prices/Calendar.json')['events']]
    calendars['Monthly']=[(r['sale'],r['ratio_hex']) for r in read(teams/'moving_policy/Clock.json')['entries']]
    tables={('Adaptive','moving_size'),('Monthly','moving_policy')}
    assert len(guard['results'])==8
    compared=0
    increases=[]
    cases=[]
    for (label,source),(share,sn,sd),paid in product(sorted(tables),(('7.75%',31,400),('10%',1,10)),(False,True)):
        cost='standard' if paid else 'free'
        scale=249001 if paid else 250000
        total=40000*micro
        gains=dict.fromkeys(months,0)
        for moment,ratio_hex in calendars[label]:
            rn,rd=float.fromhex(ratio_hex).as_integer_ratio()
            assert rd//10<rn<4*rd and total*sn<=sd*max_principal
            positive=max(0,rn*scale-rd*250000)
            n=total*sn*positive
            d=sd*rd*250000
            # The integer allowance and charges commute with upward rounding.
            whole,remainder=divmod(n,d)
            increase=max(0,whole+int(remainder!=0)+1-6200*paid)
            total+=increase
            gains[datetime.fromtimestamp(moment,UTC).strftime('%Y-%m')]+=increase
            compared+=1
        year=40000*micro+sum(gains[m] for m in months[:12])
        tail=sum(gains[m] for m in months[12:])
        assert year+tail==total
        assert year<88000*micro and tail<16000*micro and total<104000*micro
        row=dict(calendar=label,share=share,cost=cost,first_month_gain_cap_micro=gains[months[0]],
                 year_cap_micro=year,full_cap_micro=total,next4_cap_micro=tail,
                 months_possibly_reaching_4000=[m for m,v in gains.items() if v>=4000*micro])
        assert guard['results'].count(row)==1
        cumulative=40000*micro
        for m,_,v,b,_ in original[source][cost][share[:-1]]['skip']['monthly']:
            cumulative+=gains[m]
            gap=Q(cumulative,micro)-Q(b)
            assert Q(gains[m],micro)>=Q(v) and 0<=gap<Q(1,100)
            increases.append(gap)
        assert cumulative==total
        cases.append(row)
    assert compared==1772 and len(increases)==128
    save(here/'RoundingCheck.json',dict(input_digest=lock,scenarios=len(cases),
        compared_transactions=compared,compared_months=len(increases),
        max_extra_USD_vs_display=str(max(increases)),per_multiply_micro_bound=str(ulp),
        actual_multiplier_abs_error=str(multiplier_error),per_sale_error_upper_micro=str(per),
        largest_year_upper_micro=max(r['year_cap_micro'] for r in cases),
        largest_next4_upper_micro=max(r['next4_cap_micro'] for r in cases),
        largest_full_upper_micro=max(r['full_cap_micro'] for r in cases),differences=0))


if __name__=='__main__':
    lock=inputs()
    if sys.argv[1]!='pin':
        assert sys.argv[1]==lock
        solution(lock)
