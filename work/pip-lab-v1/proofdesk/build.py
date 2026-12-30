from pathlib import Path
import sys
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F.parent/'explore'))
from package import Report,need
def provided(p):
    x=p.obj(F/'Checked.json','e21924f2c90f4661dad3bc2c2e6b0d3a8ac1e57fe69ebf09b71b8393bdebdeb4')
    a=p.obj(F/'Cases.json',x['cases'])
    p.read('teams/pilot_math/Reference.json',x['reference'])
    p.read(F/'check.py',x['code'])
    seal=p.obj(F/'Seal.json',a['frozen'])
    for k,d in seal['files'].items():p.read(F/k,d)
    need(len(x['needed_strict'])==len(a['grid'])==120,'incomplete')
    return [dict(row,need_strict=v) for row,v in zip(a['grid'],x['needed_strict'],strict=True)]
if __name__=='__main__':Report(F,'Trials',provided).run(sys.argv[1:])
