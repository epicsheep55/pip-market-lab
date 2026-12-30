"""Read-only isolated release regression. Run with Python 3.12 and Node available."""
import json
from pathlib import Path
import runpy
import sys

here=Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12) and __debug__
owners=json.loads((here/'Owners.json').read_bytes())
assert [row['id'] for row in owners]==['visual','precision','critic']
for row in owners:
    assert (here/row['file']).is_file()
for probe in ('precision/probe.py','critic/lifecycle.py'):
    runpy.run_path(str(here/probe),run_name='__main__')
observed=runpy.run_path(str(here/'matrix.py'))['exercise']()
assert observed==json.loads((here/'Result.json').read_bytes())
print('PASS',observed['renders'],'Checks card renders across two client versions and four projections')
