"""Bind first proposal, checked baseline, grid, design and economic implementation before running challenge."""
from pathlib import Path
import json,runpy,sys
here=Path(__file__).resolve().parent
r=runpy.run_path(str(here/'replay.py'))
cfg,_=r['binding']()
pin={'version':'PIP-184-1','windows':'validation, later','costs':'standard, stress',
     'protocol':r['PLAN'],'receipt':r['RUN'],'arm':r['ARM'],'proposal':r['PAPER'],
     'inputs':cfg['sources'],'preflight':{},'engine':cfg['rules'],'python':sys.version.split()[0]}
for name in ('Plan.md','replay.py','Baseline.json','Rankings.jsonl','seal.py'):
    pin['preflight'][name]=r['digest']((here/name).read_bytes())
r['check'](pin['preflight']['Baseline.json']=='b42a3395ee68995e5b081fa81ee8d06ed6422df13c51c48a62c6ec644d658d86','baseline changed')
r['check'](pin['preflight']['Rankings.jsonl']=='8371cf4861676c1e048267c21b5b4b55310d0facd91604cb174b7b2bd33c87c7','grid changed')
print(r['immutable']('Seal.json',r['encode'](pin)))

