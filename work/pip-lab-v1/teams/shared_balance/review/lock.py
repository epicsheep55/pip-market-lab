"""Receipt for the independent calculation, verified before opening price files."""
from datetime import UTC,datetime
import json
import sys
from observations import HERE,INPUT,require,sha
from test_rebuild import checks

def record(file,details,create=False):
    p=HERE/file
    if create and not p.exists():
        with p.open('x',encoding='ascii',newline='\n') as h:
            json.dump({'utc':datetime.now(UTC).isoformat(),'details':details},h,indent=2,sort_keys=True)
            h.write('\n')
    require(json.loads(p.read_bytes())['details']==details,'receipt mismatch '+file)
    return sha(p)

def locked(create=False):
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
    names=checks()
    design=sha(HERE.parent/'Protocol.md')
    require(design=='8ce6019880c8c89df734b6173f211dccdac92740af9d5a59c871579d7d391c41','design changed')
    files=['observations.py','rebuild.py','test_rebuild.py','Design.md','lock.py']
    return record('seal.json',dict(protocol=design,tests=names,inputs=INPUT,
                  files={n:sha(HERE/n) for n in files}),create)

if __name__=='__main__':
    print(locked(True))
