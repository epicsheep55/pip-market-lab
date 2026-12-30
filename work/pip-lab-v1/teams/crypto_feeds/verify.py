"""Offline PIP-231 reproducibility. Python 3.12 -B -I -S. No writes unless 'seal' mode."""
from pathlib import Path
from hashlib import sha256
from urllib.parse import urlparse, unquote
import subprocess, json, re, sys

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[1]
paths=('Plan.md','README.md','FirstDraft.md','exchanges/Findings.md','dex/Findings.md','aggregators/Findings.md',
       'challenge/Review.md','Proof.json','proof.py','verify.py')
def must(cond):
    if not cond:raise ValueError('evidence mismatch')
def seal():
    references=[]
    external=set()
    fingerprints={}
    sources={}
    for name in paths:
        path=ROOT/name
        must(path.is_file() and path.resolve()==path)
        blob=path.read_bytes()
        fingerprints[name]=sha256(blob).hexdigest()
        if not name.endswith('.md'):continue
        sources[name]=blob.decode('utf8')
        for match in re.finditer(r'\]\(([^)]+)\)',sources[name]):
            v=urlparse(match.group(1))
            if v.scheme:
                must(v.scheme=='https' and v.netloc and not v.username and not v.password)
                external.add(v.geturl())
            else:
                p=(path.parent/unquote(v.path)).resolve()
                must(p.is_relative_to(LAB) and p.is_file())
                references.append(p.relative_to(LAB).as_posix())
    q=subprocess.run([sys.executable,'-B','-I','-S',str(ROOT/'proof.py')],capture_output=True,timeout=5,check=True)
    calc=json.loads(q.stdout)
    must(not q.stderr and calc==json.loads((ROOT/'Proof.json').read_bytes()) and calc['synthetic'] is True)
    a,b,c=calc['small'],calc['large'],calc['counts']
    insist=['0.617',a['debit'],a['now']['illustrative_gross'],a['stress']['illustrative_gross'],
            f"{float(b['qty']):,.3f}",str(c['dex_three_chains']),str(c['dex_known_per_chain']['2000'])]
    for term in insist:
        for nm in ('challenge/Review.md','README.md'):must(term in sources[nm])
    for days in (30,31):
        for m in (1,30):
            n=c['metered_cmc_credits'][str(days)][str(m)]
            must(format(n,',') in sources['aggregators/Findings.md'])
    must('0.4319¢' in sources['README.md'] and '0.004319' in sources['challenge/Review.md'])
    return dict(task='PIP-231',operator='crypto_feeds',specialists=['exchanges','aggregators','dex'],critic='challenge',
                market_calls_in_study=0,public_references=len(external),url_check='local formatting only',
                local_links=references,synthetic_proof_repeated=True,agreement_terms=insist,files=fingerprints)
if __name__=='__main__':
    must(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__)
    must(sys.argv[1:] in (['seal'],['check'],['preview']))
    decision=seal()
    doc=(json.dumps(decision,indent=2,sort_keys=True)+'\n').encode('ascii')
    dest=ROOT/'Receipt.json'
    if sys.argv[1]=='seal':
        with dest.open('xb') as f:f.write(doc)
    if sys.argv[1]!='preview':must(dest.read_bytes()==doc)
    print(sha256(doc).hexdigest(),len(decision['files']),len(decision['local_links']),decision['public_references'])
