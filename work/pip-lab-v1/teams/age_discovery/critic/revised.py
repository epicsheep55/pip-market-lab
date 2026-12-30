"""Inject three real import aliases into the unchanged archived AST tests."""
import ast,hashlib,runpy,sys,asyncio
from pathlib import Path
HERE=Path(__file__).resolve().parent
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
script=sys.argv.pop(1)
assert script in ('replay','queue','cycles','saturation')
env=runpy.run_path(str(HERE/(script+'.py')))
original=env['probe']['load']
def load(root):
    e=original(root)
    if root!=env['probe']['BASE']:
        imported={x.asname:x.name for n in ast.parse((root/'data/feeds.py').read_bytes()).body
                  if isinstance(n,ast.ImportFrom) and n.module=='data.discovery'
                  for x in n.names if x.asname and x.asname.startswith('LAUNCH_')}
        assert imported=={'LAUNCH_MIN_AGE':'MIN_AGE','LAUNCH_MAX_AGE':'MAX_AGE','LAUNCH_CAP':'PER_SCAN'}
        for name,original_name in imported.items():setattr(e.f,name,getattr(e.q,original_name))
    return e
if script=='replay':
    env['probe']['report'].__globals__['load']=load
    env['press']['run'].__globals__['load']=load
elif script=='saturation':
    env['run'].__globals__['load']=load
    env['main']=env['run']
else:
    env['main'].__globals__['load']=load
asyncio.run(env['main']())
