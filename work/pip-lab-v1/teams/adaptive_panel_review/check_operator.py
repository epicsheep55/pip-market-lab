"""Check the public-facing operator narrative against the previously sealed independent rows."""
import json
import re
from decimal import Decimal as D
from inspect_results import table,split,EVIDENCE
from reconstruct import HERE, LAB, check, fingerprint, record

OP=LAB/'adaptive_panel'

def money(x,places=2):
    return ('−' if x<0 else '')+'$'+format(abs(x),f',.{places}f')

def run():
    check(fingerprint(HERE/'Evidence.json')==EVIDENCE,'independent release')
    readme=(OP/'README.md').read_text(encoding='utf-8')
    links=re.findall(r'\]\(([^)]+)\)',readme)
    for link in links:
        t=(OP/link).resolve()
        check(t.is_relative_to(LAB) and t.is_file(),link)
    agreement=json.loads((OP/'Agreement.json').read_bytes())
    check(agreement['mismatches']==0 and agreement['reference']==EVIDENCE and
          agreement['result']==fingerprint(OP/'Result.json'),'operator agreement')
    check(agreement['maximum']['dollars']<=1e-6 and agreement['maximum']['fraction']<=1e-10,'tolerances')
    cols=0
    for k,qty in agreement['matched'].items():
        rows=table(k)
        check(qty==len(rows),'matched rows')
        cols+=len(rows[0])*len(rows)
    check(cols==agreement['fields']==318632,'comparison fields')
    check(fingerprint(OP/'Seal.json') in readme,'operator seal')
    a,l,m,y,g=(split(table(k)) for k in ('Accounts','Late','Months','Starts','Rolling'))
    def acct(s='leader',t=a,c='standard',mode='retain'):
        return t[s,c,mode][0]
    def cash(*args):
        return D(acct(*args)['cash'])
    rows=[x.strip('|').split('|') for x in readme.splitlines() if x.startswith('|')][2:]
    check(len(rows)==7,'table rows')
    names=('leader','two','exclude','blend','spy','qqq','cash')
    for row,s in zip(rows,names):
        r=acct(s)
        expected=[money(cash(s)),money(D(r['net'])/D(r['months'])),
                  format(D(r['drawdown']),'.2%') if s!='cash' else '0%',
                  money(cash(s,a,'stress')),money(cash(s,l))]
        check([k.strip() for k in row[1:]]==expected,f'{s} {row} versus {expected}')
    key='leader','standard','retain'
    path=m[key]
    lead=D(acct()['net'])
    high=max(g[key],key=lambda r:D(r['net']))
    same=next(r for r in y[key] if r['start']==high['start'])
    best=max(D(r['net']) for r in path)
    firstyear=D(path[11]['closing'])-40000
    first16=D(path[15]['closing'])-40000
    later=D(path[48]['opening'])
    paid_path=m['leader','standard','pay']
    paid_row=acct(mode='pay')
    peak=max(paid_path,key=lambda r:D(r['net']))
    checks=[
        ('**Picking',[money(cash('spy')-cash(),0),money(lead),'$40,000',money(lead/114),'$4,000',
                       money(D(high['net'])),'$48,000']),
        ('- The strategy built around NVIDIA and Alphabet ranked first on prior-year gains at 86 of 114 decisions.',[money(cash()-cash('exclude'))]),
        ('- The leader made $',[money(firstyear),money(first16),money(later),money(cash()-later),
                                '$40,000',money(cash('leader',l)-40000)]),
        ('- The leader beat SPY',[money(max(D(r['net']) for r in y[key])),
                                  money(min(D(r['net']) for r in y[key])),money(D(high['opening'])),
                                  '$40,000',money(D(same['net'])),'$48,000',money(best),money(lead-best)]),
        ('- The leader made 50',[money(cash('ai_growth'))]),
        ('The separate monthly',[ '$40,000',money(D(paid_row['paid'])),money(D(paid_row['paid'])/114),
                                   money(D(paid_row['cash'])),money(D(paid_row['net'])/114),'$4,000',
                                   money(D(peak['net'])),money(D(peak['opening'])),money(D(peak['paid']))])]
    for label,amounts in checks:
        lines=[x for x in readme.splitlines() if x.startswith(label)]
        check(len(lines)==1,'README wording changed '+label)
        actual=re.findall(r'−?\$[0-9,]+(?:\.[0-9]+)?',lines[0])
        check(actual==amounts,f'{label} {actual} versus {amounts}')
    picks=table('Choices')
    check(sum(r['leader']=='ai_growth' for r in picks)==86 and sum(not r['leader'] for r in picks)==9
          and sum(p['leader']!=q['leader'] for p,q in zip(picks,picks[1:]))==20,'selection counts')
    check(len(y[key])==103 and sum(D(x['net'])>D(z['net']) for x,z in zip(y[key],y['spy','standard','retain']))==47,
          'annual superiority')
    check(acct()['closures']=='50' and acct('blend')['closures']=='172' and acct()['goal_months']=='15'
          and acct()['loss_months']=='34' and paid_row['full_payouts']=='0','closure and monthly counts')
    check(high['start']=='2023-11' and peak['month']=='2026-04','peak dates')
    receipt=dict(checked_operator_readme=fingerprint(OP/'README.md'),check_script=fingerprint(HERE/'check_operator.py'),
                 independent_evidence=EVIDENCE,operator_agreement=fingerprint(OP/'Agreement.json'),
                 table_values=len(rows)*5,narrative_amounts=sum(len(values) for _,values in checks),
                 comparison_fields=cols,links=len(links),numerical_corrections=[],
                 interpretation='The operator clarified the 86 AI wins as first place on prior-year gains in 86 of 114 decisions. The updated wording agrees with the rankings.')
    print(record('OperatorCheck-'+receipt['checked_operator_readme'][:10]+'.json',receipt))

if __name__=='__main__':
    run()
