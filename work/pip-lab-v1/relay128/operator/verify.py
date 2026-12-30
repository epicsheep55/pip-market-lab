"""Verify the 128-owner audit and the independent figures. No collector or trading process is called."""
from pathlib import Path
from decimal import Decimal as D
from urllib.parse import unquote,urlsplit
import hashlib,json,re,subprocess,sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
ROOT=LAB.parents[1]
TEAM="evidence50 execution costs robustness ideas routing opportunity validation dataset visual challenge".split()
RECHECK=('evidence50/critic/launch.py','evidence50/critic/ownership.py','operator/census.py','operator/separation.py',
         'operator/reuse.py','operator/joint.py','opportunity/critic/joint.py','operator/display.py')
def iconfirm(cond,reason):
    if not cond:raise ValueError(reason)
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def links(p):
    count=0
    for name in re.findall(r'!?\[[^\]\n]*\]\(([^)\n]+)\)',p.read_text(encoding='utf-8-sig')):
        url=urlsplit(name)
        iconfirm(not url.scheme and not url.netloc,'Unexpected remote link '+p.name)
        ref=(p.parent/unquote(url.path)).resolve() if url.path else p
        iconfirm(ref.is_relative_to(ROOT) and ref.is_file(),str(ref))
        count+=1
    return count
def run(path):
    result=subprocess.run([sys.executable,'-B','-I','-S','relay128/'+path],cwd=LAB,capture_output=True,timeout=240)
    iconfirm(result.returncode==0, path+' '+(result.stderr+result.stdout)[-500:].decode('utf8','replace'))
def audit():
    iconfirm(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__,'Python 3.12 -B -I -S')
    iconfirm(sys.argv[1:] in ([],['--teams']),'Use no option or --teams for all team suites')
    ext=json.loads((HERE/'Checks.json').read_bytes())['checks']
    inv=json.loads((HERE/'Inventory.json').read_bytes())
    iconfirm(len(ext)==len(inv['teams'])==11,'Missing team')
    docs=[HERE/k for k in ('Teams.md','Boundaries.md','Report.md','Reuse.md','Scope.md')]+[HERE.parent/'evidence50/critic/Ownership.md',HERE.parent/'Brief.md']
    for i,(lead,r,meta) in enumerate(zip(TEAM,ext,inv['teams'],strict=True)):
        f=lead+'/verify.py'
        iconfirm(lead==r['team']==meta['lead'] and i+436==r['task']==meta['id'] and r['command']=='relay128/'+f and r['exit_code']==0,lead)
        iconfirm(digest(HERE.parent/f)==meta['hashes']['verify.py'],lead+' verifier changed')
        docs.append(HERE.parent/lead/'Review.md')
    n=sum(links(f) for f in docs)
    for f in RECHECK:run(f)
    if sys.argv[1:]:
        for lead in TEAM:run(lead+'/verify.py')
    r=json.loads((HERE/'Joint.json').read_bytes())
    iconfirm(r['interval_count']==171384 and r['forward_trades']==0,'Interval count')
    lines=[x for x in r['results'] if x['label'].startswith('restart/')]
    iconfirm(len(lines)==12 and sum(x['keep'] for x in lines)==212 and sum(x['count'] for x in lines)==234,'Restart sample')
    for i,cap in enumerate(('7.934214857801','7.959939488','7.985967929')):
        iconfirm(max(D(x['without_common_week'][i]) for x in lines)==D(cap),'Unexpected restart balance')
    iconfirm(r['summaries']['full']['own_week_removed']['above']==12,'Full check')
    iconfirm(r['summaries']['restart']['all_cash'][0]['above']==8,'Original restart gains')
    print('128 proof files, 11 leads, 8128 pairs, 21 examined, 3 shared calculations,',n,'references in',len(docs),'documents. 36 balances checked, no fresh sales.')
    print('Team suites replayed.' if sys.argv[1:] else 'Saved team checks bound. Run with --teams to replay all eleven.')
if __name__=='__main__':audit()
