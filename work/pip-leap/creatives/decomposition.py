"""Cost identities on observed ticket paths, without optimizing or changing trades."""
from fractions import Fraction as Q
from validate_earlier import HERE,save
from csv import DictReader
def read(filename):
    with (HERE/filename).open(encoding='utf8') as f:return list(DictReader(f))
def decompose(rows):
    principal=sum(int(r['stake']) for r in rows)
    sales=sum(Q(int(r['stake'])*int(r['exit']),int(r['opening'])) for r in rows)
    delta=sum(int(r['delta']) for r in rows)
    fixed=6129*len(rows) if rows[0]['case']=='corrected_adverse' else 0
    factor=Q('0.9680325452380952') if fixed else Q(998,1002) if rows[0]['case']=='primary' else Q(995,1005)
    floor_loss=sales*factor-principal-fixed-delta
    assert 0<=floor_loss<len(rows)
    return dict(n=len(rows),principal_turnover=principal,actual_net=delta,raw_gain_before_costs=float(sales-principal),
         proportional_deduction=float(sales*(1-factor)),fixed_fees=fixed,sale_floor_loss=float(floor_loss),
         extra_flat_cost_per_sale_to_erase_gain=float(Q(delta,len(rows))) if delta>0 else None,
         theoretical_symmetric_break_even_bp=float(10000*(sales-principal)/(sales+principal)) if not fixed else None)
if __name__=='__main__':
    data=read('earlier-trades.csv')+read('stress-trades.csv')
    parts={}
    for m in ['C02','C04']:
        parts[m]={}
        for case in ['primary','combined','corrected_adverse']:
            rows=[r for r in data if r['model']==m and r['case']==case]
            parts[m][case]=decompose(rows)
            print(m,case,parts[m][case])
    save('decomposition.json',dict(units='micro-USDT unless basis points',method='Same historical ticket sizes and times. Break-even rate is 10000*(raw sale total - principal turnover)/(raw sale total + principal turnover), ignoring sub-micro floors, no fixed fees. A descriptive identity, not an optimized strategy or quote.',cases=parts))
