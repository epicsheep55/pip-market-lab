"""PIP-238 local checks. Explicit list excludes every remote collector."""
from pathlib import Path
import sys,subprocess,hashlib,json,re,urllib.parse
HOME=Path(__file__).resolve().parent
SCRIPTS=[
    ('guards.py',),('chain.py',),('sizing.py',),
    ('independent/market_source.py','final'),('independent/snapshot_review.py',),
    ('independent/compare_sizes.py',),('independent/index_review.py',),
    ('discrete/audit.py','final'),('independent/keys.py','final'),
    ('independent/diagnostics.py','final'),('independent/missing_review.py',),
    ('discrete/failures.py',),('recent/replay.py',),('independent/short_replay.py',),
    ('independent/short_compare.py',)]
def check(a,msg):
    if not a:raise ValueError(msg)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.argv[1:]==[],'Python 3.12 -B -I -S')
    destination=HOME/'Verified.json'
    markers={p for p in HOME.rglob('*.start')}
    check(len(markers)==14,'markers')
    for args in SCRIPTS:
        p=HOME/args[0]
        check(p.resolve()==p and HOME in p.parents,'path')
        result=subprocess.run([sys.executable,'-B','-I','-S',str(p),*args[1:]],cwd=p.parent,capture_output=True,timeout=90)
        if result.returncode:
            print(result.stderr.decode('utf-8','replace')[-1800:])
            raise ValueError('failed '+args[0])
        print('verified',*args,flush=True)
    check({p for p in HOME.rglob('*.start')}==markers,'new request')
    links=0
    for p in HOME.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
            if '://'in link or link.startswith('#'):continue
            target=(p.parent/urllib.parse.unquote(link.split('#')[0])).resolve()
            check(target.exists() or target==destination,f'broken {p.name} -> {link}')
            links+=1
    files={}
    for p in sorted(HOME.rglob('*')):
        if p==destination or not p.is_file()or '__pycache__' in p.parts:continue
        check(p.resolve()==p and HOME in p.parents,'study file')
        files[p.relative_to(HOME).as_posix()]=digest(p)
    report=dict(task='PIP-238',offline_checks=len(SCRIPTS),file_hashes=files,local_links=links,
                observed_requests=len(markers),new_requests=0,personal_accounts=0,real_orders=0,repeatable_income_established=False)
    raw=(json.dumps(report,sort_keys=True,indent=2)+'\n').encode()
    if not destination.exists():
        with destination.open('xb')as f:f.write(raw)
    check(destination.read_bytes()==raw,'changed source, result or artifact')
    print('Verified',len(SCRIPTS),'checks,',len(files),'files,',links,'local links',digest(destination))
if __name__=='__main__':main()
