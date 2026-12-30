"""Read-only verification. Recompute into memory and compare with the existing local receipts."""
from __future__ import annotations
import csv, hashlib, io, json, re
from pathlib import Path
from urllib.parse import unquote
import study
from market import ROOT, check, sha, verify

def verify_csv(name, rows):
    text = io.StringIO(newline='')
    out = csv.DictWriter(text,fieldnames=list(rows[0]),lineterminator='\n')
    out.writeheader()
    out.writerows(rows)
    dest = ROOT/name
    check(hashlib.sha256(text.getvalue().encode('utf8')).hexdigest()==sha(dest),'altered result '+str(name))
    print(dest.relative_to(ROOT),len(rows),'match')

def verify_json(name, item):
    dest = ROOT/name
    saved = json.loads(dest.read_text('utf8'))
    if 'utc' in saved and 'utc' in item:
        item['utc'] = saved['utc']
    if 'python' in saved and 'python' in item:
        check(saved['python'].startswith('3.12.') and item['python'].startswith('3.12.'),'Python 3.12')
        item['python'] = saved['python']
    check(item==saved,'altered receipt '+str(name))
    print(dest.relative_to(ROOT),'match')

def links():
    count = 0
    for f in ROOT.rglob('*.md'):
        for url in re.findall(r'\]\(([^)]+)\)',f.read_text('utf8')):
            if url.startswith(('https://','http://','#')):
                continue
            check((f.parent/unquote(url.split('#',1)[0])).exists(),str(f)+' missing '+url)
            count += 1
    return count

if __name__=='__main__':
    verify()
    check((ROOT/'Freeze.json').is_file() and (ROOT/'wait_for_growth/Freeze.json').is_file(),'missing seal')
    study.dump, study.record = verify_csv, verify_json
    from wait_for_growth import wait
    import summary, controls, milestones
    study.study()
    controls.compare()
    wait.run()
    summary.report()
    milestones.milestones()
    release = ROOT/'Release.json'
    if release.exists():
        receipt = json.loads(release.read_text('utf8'))
        for name,digest in receipt['files'].items():
            check(sha(ROOT/name)==digest,'release drift '+name)
        check(receipt['links']==links(),'link count')
    print('All original and supplemental checks passed.',links(),'local links')
