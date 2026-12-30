"""Operator validation against evidence from both lead and independent reviewer."""
from pathlib import Path
import csv,hashlib,json,sys
RUN=Path(__file__).resolve().parent
TEAMS=RUN.parents[1]/'teams'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def check(path,entries):
    for k,v in entries.items():
        p=path/k
        assert p.resolve()==p and p.is_relative_to(path) and p.is_file() and sha(p)==v,k
    return len(entries)
def manifest(d,pin):
    p=d/'SHA256SUMS'
    assert sha(p)==pin
    rows=[q.split('  ',1)for q in p.read_text().splitlines()]
    items={k:v for v,k in rows}
    assert len(rows)==len(items)
    return check(d,items)
def verify():
    assert __debug__ and sys.version_info[:2]==(3,12)
    first=TEAMS/'hold_extension'
    m=first/'handoff.json'
    assert sha(m)=='a1864085123ee0b6e42ef241075d459a905a664fda1b07599ea2a36827aba81a'
    x=read(m)
    assert check(first,x['files'])==24 and x['repeat_hashes_match']and x['lead_tests']==12 and x['review_tests']==37
    with (first/'comparisons.csv').open(newline='')as f:rows=list(csv.DictReader(f))
    a,b=[r for r in rows if r['window']=='full']
    assert a['group']=='majors' and int(a['net'])==2893313 and int(a['sales'])==109 and int(a['extensions'])==45
    assert int(b['net'])==-1677690 and int(a['first_hold'])>int(a['net'])and int(a['worst_exclusion'])<0
    assert all(int(q['net_difference'])==int(q['net'])-int(q['fixed_net'])==int(q['gross_change'])+int(q['friction_saved'])==int(q['extension_delta'])+int(q['remainder'])for q in rows if q['net_difference'])
    assert all(q['passes']=='False'for q in rows)
    d=TEAMS/'extension_history'
    assert manifest(d,'e1bd02423224070006ab5e7a263d75a4055fe928866a136455af095016f58ecb')==38
    assert manifest(d/'review','3d49ac25557117d538c895c29a97be5b39e2fdd61bbe02f40010a2f585a19385')==16
    y=read(d/'Findings.json')
    z=read(d/'review/Match.json')
    u=read(d/'review/Supplement.json')
    assert y['full_unresolved']==y['full_scenarios']==72 and y['gates_passed']==0 and y['most_sales_any_scenario']==79
    assert sha(d/'results/Receipt.json')==y['source_receipt'] and sha(d/'review/Match.json')==y['independent_match']
    assert z['pass_all'] and not z['differences'] and not u['issues']
    for k,v in {'cases_rows':2952,'trades_rows':15796,'renewals_rows':16376,'first_rows':328,'btc_rows':328}.items():
        assert z['checks'][k]==v
    assert u['counts']['criteria_rows']==u['counts']['window_rows']==82
    result=dict(hold_extension=sha(m),alternative_sums=sha(d/'SHA256SUMS'),alternative_review=sha(d/'review/SHA256SUMS'),scored_windows=82,
        original_scenarios=360,replay_sales_count=z['checks']['trades_rows'],replay_scenarios=z['checks']['cases_rows'],full_unresolved=72,most_sales=79)
    p=RUN/'extension-check.json'
    payload=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1:]==['record']and not p.exists():
        with p.open('xb')as f:f.write(payload)
    assert p.read_bytes()==payload
    print('verified',sha(p))
if __name__=='__main__':verify()
