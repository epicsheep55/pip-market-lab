"""Descriptive accounting bridge after observing results. No new rules."""
from pathlib import Path
from decimal import Decimal as D,localcontext
import json,sys,hashlib
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from source import check,PRECISION
from replay import START,strings
from proof import save,enc

EXPECTED='1e0de013519b4895cbf25cb956d6030f95ca2f8599dc671a32a53810027784a5'
NAMES=('passive','trend','breadth')
COMPARISONS=(('trend','breadth'),('passive','trend'),('passive','breadth'))

def compute(q):
    ps=q['decisions']
    std=q['summaries']['standard']
    out={'study':EXPECTED,'comparisons':{},'books':{}}
    for name in NAMES:
        gross=START
        for q in ps:
            if q[name]:
                gross *= D(q['close'])/D(q['open'])
        end=D(std[name]['all']['ending_value'])
        paid=D(std[name]['all']['fees'])
        out['books'][name]={'before':gross,'after':end,'charged':paid,'drag':gross-end,
                           'compounding_effect':gross-end-paid}
    for large,small in COMPARISONS:
        mult=D(1)
        changed=[]
        for m in ps:
            if m[large]==m[small]:
                continue
            check(m[large] and not m[small],'Unexpected switched month')
            ratio=D(m['close'])/D(m['open'])
            mult*=ratio
            changed.append({'period':m['period'],'signal':m['signal_date'],'held_by':large,
                            'omitted_by':small,'gross_pct':100*(ratio-1),
                            'sectors_above_200':m['sectors_above_200']})
        lhs,rhs=(out['books'][k] for k in (large,small))
        gross_gap=lhs['before']-rhs['before']
        gap=lhs['after']-rhs['after']
        drag=rhs['drag']-lhs['drag']
        check(abs(lhs['before']-mult*rhs['before']) < D('1e-74'),'Gross factor mismatch')
        check(abs(gross_gap+drag-gap)<D('1e-66'),'Cost bridge mismatch')
        out['comparisons'][large+'_'+small]={
            'months':changed,'count':len(changed),'positive':sum(i['gross_pct']>0 for i in changed),
            'pct':100*(mult-1),'gross_factor':mult,'gap_gross':gross_gap,'gap_net':gap,
            'gap_due_to_total_cost_effect':drag,'gap_due_to_charges_only':rhs['charged']-lhs['charged']}
    return strings(out)

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
          'Require Python 3.12 -B -I -S')
    check(sys.argv[1:] in (['save'],['check']),'save or check')
    b=(HERE/'primary/Study.json').read_bytes()
    check(hashlib.sha256(b).hexdigest()==EXPECTED,'Unverified study')
    with localcontext() as ctx:
        ctx.prec=PRECISION
        result=compute(json.loads(b))
        print('Attribution', save(HERE/'Attribution.json',enc(result),sys.argv[1]=='save'))
