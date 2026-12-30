"""Keep the initial incorrectly pooled payout-count test and verify the corrected scope."""
from pathlib import Path
from decimal import Decimal as D
import re

from inspect_results import table
from reconstruct import HERE, check, fingerprint, record

def check_text():
    docs={f:fingerprint(HERE/f) for f in ('README.md','Method.md','check_report.py')}
    links=[]
    for name in ('README.md','Method.md'):
        content=(HERE/name).read_text(encoding='utf-8')
        for link in re.findall(r'\]\(([^)]+)\)',content):
            target=(HERE/link).resolve()
            check(target.is_file() and target.is_relative_to(HERE.parents[1]),'local link')
            links.append(link)
    pay=[r for r in table('Months') if r['strategy']=='leader' and r['mode']=='pay']
    wrong_count=sum(D(r['paid'])>0 for r in pay)
    check(wrong_count!=27,'reproduce erroneous all-costs assertion')
    out={'checked_links':len(links),'source_hashes':docs,
         'preserved_failed_check':{'reason':'The first ad hoc report check pooled three cost scenarios before testing the standard count.',
             'rows':len(pay),'pooled_payments':wrong_count,'incorrectly_expected':27,
             'correction':'Filter standard charges before testing 27 partial payments. No strategy, ledger, output or report claim changed.'}}
    for cost in ('lower','standard','stress'):
        scope=[r for r in pay if r['cost']==cost]
        paid=sum(D(r['paid']) for r in scope)
        payments=sum(D(r['paid'])>0 for r in scope)
        check(len(scope)==114 and all(D(r['paid'])<4000 for r in scope),'payout totals')
        if cost=='standard':
            check(payments==27 and paid==D('25741.60'),'standard payments')
        out[cost]=dict(months=len(scope),positive=payments,paid=format(paid,'.2f'))
    lead=next(r for r in table('Accounts') if (r['strategy'],r['cost'],r['mode'])==('leader','standard','retain'))
    check(format(D(lead['net'])/D(lead['months']),'.2f')=='783.79','mean gain')
    return out

if __name__=='__main__':
    print(record('ReportCheck.json',check_text()))
