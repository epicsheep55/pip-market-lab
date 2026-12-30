"""Validate the displayed tables against the annual inputs and frozen calculations."""
import sys,hashlib,re,json
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as c

root=c.HERE
data=c.FACTS
rows=data['years']
computed=json.loads((root/'Checked.json').read_bytes())
facts=computed['rows']
report=(root/'README.md').read_text(encoding='utf-8')
def nums(key):
    return [format(r[key],',') for r in rows]
def pcts(key):
    return [r[key]+'%' for r in facts]
def yoy(key):
    return ['—']+[r['gaap_growth_pct'][key].replace('-','−')+'%' for r in facts[1:]]
def derived(key):
    return [format(r[key],',') for r in facts]
def verify():
    assert __debug__
    with patch.object(sys,'argv',['check.py']):
        c.main()
    tables=[]
    for part in report.split('\n\n'):
        if part.startswith('|'):
            t=[[v.strip() for v in line.split('|')[1:-1]] for line in part.splitlines()]
            assert all(len(v)==len(t[0]) for v in t)
            tables.append(t[2:])
    assert list(map(len,tables))==[11,13,3,4]
    expected=[
        nums('revenue'),yoy('revenue'),pcts('gross_margin_pct'),nums('operating_income'),
        pcts('operating_margin_pct'),['—']+[(('+' if D(r['op_margin_change_pp'])>0 else '')+r['op_margin_change_pp']).replace('-','−') for r in facts[1:]],
        nums('net_income'),pcts('net_margin_pct'),nums('data_center'),pcts('data_center_mix_pct'),
        [', '.join(str(v)+'%' for v in y['direct_customer_revenue_pct_10plus']) or 'None' for y in rows],
        nums('cfo'),nums('capex'),derived('cash_less_purchases'),pcts('cash_less_purchases_margin_pct'),
        nums('principal_paid'),derived('issuer_fcf'),nums('sbc'),nums('repurchase_cash'),
        nums('diluted_shares_as_filed'),nums('diluted_shares'),yoy('diluted_shares'),
        ['$'+r['cash_per_common_unit'] for r in facts],['—']+[r['cash_per_share_growth_pct']+'%' for r in facts[1:]]
    ]
    for shown,ref in zip(tables[0]+tables[1],expected,strict=True):
        assert shown[1:]==ref,(shown[0],shown[1:],ref)
    for a,r in zip(tables[2],facts[1:],strict=True):
        status='All three pass' if all(r['three_accounting_conditions']) else 'Margin fails'
        if status=='Margin fails':
            assert r['three_accounting_conditions']==[True,False,True]
        assert a==['FY'+str(r['year']),status,'$'+r['mechanical_boundary_at_filing'],'$'+r['mechanical_boundary_on_common_basis']]
    for a,r in zip(tables[3],rows,strict=True):
        assert a==['FY'+str(r['year']),r['end'],f"[{r['released']}]({r['release']})",f"[{r['filed']}]({r['index']})",f"[FY{r['year']} 10-K]({r['source']})"]
    ratio=D(c.cash(rows[-1]))*rows[-2]['diluted_shares']/(c.cash(rows[-2])*rows[-1]['diluted_shares'])
    decline=c.pct(D(60)-ratio*35,60)
    assert f'implied share price falls {decline}%' in report
    approved={data['split']['source']}|{r[k]for r in rows for k in ('release','source','index')}
    links=re.findall(r'\]\(([^)]+)\)',report)
    seen=set()
    for url in links:
        if url.startswith('https://'):
            assert url in approved
            seen.add(url)
        elif url.startswith('#'):
            assert url=='#dated-inputs' and '## Dated inputs' in report
        else:
            assert (root/url).exists()
    assert seen==approved
    results=dict(checked_rows=sum(map(len,tables)),links=len(links),unique_public_references=len(seen),
                 illustrative_decline_pct=decline,sha256={f:hashlib.sha256((root/f).read_bytes()).hexdigest()
                 for f in ('Facts.json','check.py','Checked.json','README.md','release.py')})
    saved=root/'Release.json'
    buf=(json.dumps(results,sort_keys=True,indent=2)+'\n').encode('ascii')
    if sys.argv[1:]==['save']:
        with saved.open('xb')as out:out.write(buf)
    elif sys.argv[1:]:
        raise SystemExit('optional one-time save')
    assert saved.read_bytes()==buf
    print(results['checked_rows'],'matched rows,',results['links'],'links,',hashlib.sha256(buf).hexdigest())
if __name__=='__main__':
    verify()
