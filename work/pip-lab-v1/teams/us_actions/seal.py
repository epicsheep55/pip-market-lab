import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import *
x={f:sha((HERE/f).read_bytes())for f in ['Plan.md','ledger.py','sessions.py','guards.py','fixture.py','Synthetic.csv','fetch.py','policy.py','required.py','branch.py','public/branches.record','public/documents.record','required_fields/license.record','branch_format/license.record']}
print(output(HERE/'EngineSeal.json',(json.dumps(x,sort_keys=True,indent=2)+'\n').encode()))
