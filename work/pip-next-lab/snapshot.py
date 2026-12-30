"""Freeze only public scanner market decisions. Never read a wallet or keys."""
import json,hashlib,sys,time
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/'pip-next'))
from dashboard.observations import _segment,_unique,_price
from core.models import Candidate, Plan
from core.storage import fingerprint
from agents.strength import MARKET, ORIGINAL
from dataclasses import asdict
def main():
    src=root.parents[1]/'outputs/crypto_consensus/runtime/mainnet'
    at=time.time()
    buffers=[]
    for suffix in ['.3','.2','.1','']:
        buf,torn=_segment(src/('decisions'+suffix+'.jsonl'))
        assert not torn
        buffers.append(buf)
    rows=[]
    for buf in buffers:
        for line in buf.splitlines():
            if not line.strip():continue
            srcrow=json.loads(line,object_pairs_hook=_unique)
            if srcrow.get('event') not in ['skip','approval','buy'] or srcrow.get('source')!='live' or srcrow.get('mode')!='live' or srcrow.get('roster') not in [ORIGINAL,MARKET]:continue
            assert srcrow['at']<=at and (not rows or rows[-1]['at']<=srcrow['at'])
            assert fingerprint(srcrow['evidence'])==srcrow['evidence_hash']
            e=asdict(Candidate(**srcrow['evidence']))
            assert e.keys()==srcrow['evidence'].keys()
            Plan(**srcrow['plan'])
            assert all(v.keys()=={'agent','reason','confidence','vote'} for v in srcrow['votes'])
            keys='at cycle symbol mint price source votes yes vetoes faults reference_only entered approved amount roster quote_coverage sniper_trigger evidence_hash market_at market_hash event mode plan evidence'
            rows.append({k:srcrow[k]for k in keys.split()if k in srcrow})
    raw=b''.join(json.dumps(r,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()+b'\n' for r in rows)
    meta={'cut':at,'count':len(rows),'approvals':sum(r['approved'] for r in rows),'entries':sum(r['entered']for r in rows),'start':rows[0]['at'],'stop':rows[-1]['at'],'sha256':hashlib.sha256(raw).hexdigest()}
    with (root/'frozen.jsonl').open('xb')as f:f.write(raw)
    with (root/'frozen_meta.json').open('x')as f:json.dump(meta,f)
    print(meta)
if __name__=='__main__':main()
