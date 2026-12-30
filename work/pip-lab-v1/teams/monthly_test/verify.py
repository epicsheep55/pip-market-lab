"""Offline replay and immutable evidence receipt, Python 3.12."""
from pathlib import Path
import datetime as dt, hashlib, json, re, subprocess, sys
from urllib.parse import unquote
P=Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12) and __debug__
receipt=P/'Receipt.json'
def files():
    return {p.relative_to(P).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(P.rglob('*')) if p.is_file() and p!=receipt and p.suffix.lower() in {'.md','.html','.py','.json','.txt','.csv'}}
if receipt.exists():
    assert json.loads(receipt.read_text(encoding='utf8'))['files']==files(),'unexpected change to evidence'
tasks=['cash_dates/check.py','study.py','timing.py','independent/source_check.py',
       'independent/review.py local calculate','independent/review.py conditional compare',
       'independent/crosscheck.py','independent/timing.py check','independent/timing_compare.py','calendar_view.py']
for task in tasks:
    proc=subprocess.run([sys.executable,'-B','-I','-S',*task.split()],cwd=P,capture_output=True)
    if proc.returncode:raise RuntimeError(proc.stderr.decode('utf8',errors='replace'))
    print('Verified',task)
links=0
for doc in P.rglob('*.md'):
    for url in re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf8')):
        if url.startswith(('https://','http://','#')):continue
        target=(doc.parent/unquote(url.split('#')[0])).resolve()
        assert target.is_file() or target==receipt,(doc.name,url)
        links+=1
if not receipt.exists():
    data={'utc':dt.datetime.now(dt.UTC).isoformat(),'python':sys.version.split()[0],'offline_checks':tasks,'links':links,'files':files()}
    receipt.write_text(json.dumps(data,indent=2)+'\n',encoding='utf8',newline='\n')
assert json.loads(receipt.read_text(encoding='utf8'))['files']==files()
print('Verified all',len(files()),'evidence hashes and',links,'local links.')
