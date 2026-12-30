"""Check local study references and evidence receipts. No network requests or user data."""
from pathlib import Path
from hashlib import sha256
import json, re, sys
from urllib.parse import urlsplit,unquote

HERE=Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12)
def sha(p):return sha256((HERE/p).read_bytes()).hexdigest()
def load(p):return json.loads((HERE/p).read_text(encoding='utf8'))

matches=load('independent/Match.json')
fixed=load('independent/fixed_sales/Result.json')
screen=load('Screen.json')
summary=load('Summary.json')
buyer=load('buyer/Summary.json')
assert matches['outcome']=='matched' and not matches['differences']
assert matches['csv_fields']+fixed['sales_effort_csv_fields_matched']==10928
assert screen['grid_fields']==3840 and screen['grid_cases']==240
assert not screen['page_errors'] and not screen['external_requests']
assert summary['sensitivity_counts']['combinations']==240
assert summary['sensitivity_counts']['annual_and_joint_pass']==6
assert load('SalesEffort.json')['both_hurdles_with_fixed_sales_effort']==6
assert summary['observations']['verified_operator_income'] is None
assert load('Public.json')['sources']['texas']['sha256']==buyer['sources']['tx21']['sha256']
checked=0
for data in (matches['input_sha256'],summary['inputs_sha256'],summary['tables_sha256'],
             screen['sha256'],load('SalesEffort.json')['sha256']):
    for p,s in data.items():
        assert sha(p)==s, p
        checked+=1
for name,h in load('independent/Checks.json')['inputs_sha256'].items():
    assert sha('independent/'+name)==h, name
    checked+=1
for name,h in fixed['inputs_sha256'].items():
    loc={'Plan.md':'independent/fixed_sales/Plan.md','check_sales.py':'independent/fixed_sales/check_sales.py',
         'Model.json':'../creative_director/recovery/Model.json'}.get(name,name)
    assert sha(loc)==h,loc
    checked+=1
archive=load('first_print/Summary.json')
for name in ['Scenarios.csv','compare.py','Evidence.json']:
    assert sha('first_print/'+name)=={**archive['tables_sha256'],**archive['inputs_sha256']}[name],name
    checked+=1

local=0
external=set()
for p in [*HERE.rglob('*.md'),HERE/'LeadCheck.html']:
    contents=p.read_text(encoding='utf-8')
    for ref in re.findall(r'\]\(([^)\n]+)\)|href="([^"]+)"',contents):
        parsed=urlsplit(ref[0] or ref[1])
        if parsed.scheme:
            assert parsed.scheme=='https'
            assert parsed.hostname in {'data.sec.gov','www.sec.gov','rga.lis.virginia.gov','fmx.cpa.texas.gov','www.gao.gov'}
            external.add(parsed._replace(fragment='').geturl())
        else:
            target=(p.parent/unquote(parsed.path)).resolve()
            assert target.is_relative_to(HERE.parent) and target.is_file(),(p.name,target.name)
            local+=1
official={urlsplit(s['url'])._replace(fragment='').geturl() for s in buyer['sources'].values()}
assert len(official)==10 and official.issubset(external)
assert all(urlsplit(v)._replace(fragment='').geturl() in external for v in load('Evidence.json')['sources'].values())
files={str(p.relative_to(HERE).as_posix()):sha(p) for p in sorted(HERE.rglob('*')) if p.is_file() and p.name!='Verification.json' and '__pycache__' not in p.parts}
receipt=dict(study='PIP-279',recorded_day_utc='2026-12-29',verified_fingerprints=checked,local_link_references=local,
             official_url_targets_without_fragments=sorted(external),verified_csv_fields=10928,screen_fields=3840,
             paid_lead_justified=False,all_file_sha256=files)
out=HERE/'Verification.json'
if '--record' in sys.argv:
    with out.open('x',encoding='utf-8',newline='\n') as stream:
        json.dump(receipt,stream,ensure_ascii=False,indent=2)
        stream.write('\n')
else:
    old=load('Verification.json')
    assert old==receipt, "Study files or references differ from the handoff."
print(f"Matched {checked} recorded fingerprints, {local} local references and {len(files)} file hashes.")
