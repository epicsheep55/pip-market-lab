"""Small summary of independent results for use after the study author releases comparison."""
from pathlib import Path
from hashlib import sha256
import json
ROOT=Path(__file__).resolve().parent
EXPECTED="b1d82950a35260b1187c9c4cab4f1ff749f04e0ef3d9f0f5291b8bb0522fbb22"

def summarize(data):
    assert len(data['windows'])==4
    rows=[]
    for label,windows in data['windows'].items():
        for panel,book in windows.items():
            c=book['candidate']
            assert len(book['omissions'])==len(c['positions'])
            assert c['net']==sum(t[5] for t in c['trades'])==sum(c['halves'])
            rows.append(dict(group=label,case=panel,net=c['net'],
                             ex_best=c['net_ex_best'],ex_name=c['net_ex_name'],
                             worst_skip=book['worst_omission'],sales=c['sales'],
                             stops=c['stops'],halves=c['halves'],mean=book['means'],
                             gates=book['conditions']))
    assert len(rows)==16
    return rows
if __name__=='__main__':
    raw=(ROOT/'quiet-verification.json').read_bytes()
    if sha256(raw).hexdigest()!=EXPECTED:raise ValueError('Independently sealed record changed')
    print(json.dumps(summarize(json.loads(raw)),indent=2))
