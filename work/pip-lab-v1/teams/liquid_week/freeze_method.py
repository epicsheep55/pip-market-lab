"""Commit the economic question first. No score is produced here."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
import json
H=Path(__file__).resolve().parent
pins={n:sha256((H/n).read_bytes()).hexdigest() for n in ('Plan.md','Interface.md','Bound.md')}
p=H/'Protocol.json'
if not p.exists():
    with p.open('x',encoding='utf8',newline='\n') as f:
        print(json.dumps(dict(pins=pins,utc=datetime.now(timezone.utc).isoformat()),sort_keys=True,indent=2),file=f)
assert json.loads(p.read_bytes())['pins']==pins
print(sha256(p.read_bytes()).hexdigest())
