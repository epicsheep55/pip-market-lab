"""Read-only offline recheck with trial01's local cached packages."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / 'operator/trial01'
PINS = {
    'data/market_checks':'3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76',
    'data/feeds':'0d1c448dc3fc08cda11ae348a62c313fdb02c5df9d76a1cced68a4cbf4bfaf03',
    'data/creator':'53268d07fd61e51f15ef632a4fa7ac0a5cc05f4f93df5983847ec707d3188438',
    'data/entry_quotes':'bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1',
    'agents/risk':'71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee',
    'agents/proof':'74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b',
    'data/reference_rate':'37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4',
    'data/route_preview':'efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b',
    'data/migration':'fda17e49f6c5e224151e967cc180f585bc17a48fa2fafe5dd7473cd92d8b15a9'
}


def check():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Use Python 3.12 -B -I -S')
    for name,pin in PINS.items():
        assert sha256((STAGE/(name+'.py')).read_bytes()).hexdigest()==pin, name
    assert sha256((HERE/'public_safety.py').read_bytes()).hexdigest()=='ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9'
    cmd = ['uv','run','--offline','--no-config','--no-project','--isolated',
           '--no-python-downloads','--python',sys.executable,'--no-build',
           '--default-index','https://pypi.org/simple','--with-requirements',
           str(STAGE/'requirements.txt'),'python','-B','-I',str(HERE/'local.py')]
    return json.loads(subprocess.run(cmd,cwd=HERE,check=True,stdout=subprocess.PIPE,timeout=90).stdout)


if __name__=='__main__':
    assert check()==json.loads((HERE/'Result.json').read_bytes())
    print('Verified original public screening predicates, batch boundaries and warning retention offline.')
