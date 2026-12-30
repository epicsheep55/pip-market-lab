"""Local evidence inclusion, receipt, arithmetic coverage and link checks."""
from pathlib import Path
import sys,re,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from accounting import HOME, sha, save

def verify():
    documents={}
    for page in (HOME/'Design.md',HOME/'Review.md'):
        links=re.findall(r'\]\(([^)]+)\)',page.read_text('utf-8'))
        assert all((HOME/link).exists() for link in links)
        documents[page.name]=len(links)
    proof=json.loads((HOME/'TransportProof.json').read_bytes())
    seal=json.loads((HOME/'Transport.json').read_bytes())
    assert all(sha(HOME/file)==h for file,h in seal['sha256'].items())
    assert all(sha(HOME/file)==h for file,h in proof['variants'].items())
    match=json.loads((HOME/'Match.json').read_bytes())
    assert match['lead']==sha(HOME.parent/'ledger'/'Results.json')
    assert match['independent']==sha(HOME/'Results.json')
    assert match['total']==65520 and match['mismatches']==0
    assert match['accounting']==sha(HOME/'Accounting.json')
    sources={'../../../venue_public/Manifest.json':'da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e',
             '../../../venue_public/Freeze.json':'ac62ff60777cc16f5757af0a7569f19f26aa1acd0db02b35d14186493ecd8bc6',
             '../../venue_archive_check/Verified-20261228T231500Z.json':'a02c35e8359bbb53c2edc644edfd855bceef12fb49212288a8dae71ca5da39cd'}
    assert all(sha(HOME/key)==value for key,value in sources.items())
    hashes={f.name:sha(f) for f in HOME.iterdir() if f.is_file() and f.name!='ReviewReceipt.json'}
    print(documents,len(hashes))
    save('ReviewReceipt.json',dict(inputs=sources,links=documents,files=hashes,observations=87528))
if __name__=='__main__':
    verify()
