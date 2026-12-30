"""Run the local paper experiments' checks in fresh Python interpreters."""
from pathlib import Path
import sys,subprocess,re,json
import native as n
def run():
    d={};folders=[n.ROOT]+sorted({p.parent for p in (n.ROOT/'teams').glob('*/test_*.py')})
    for base in folders:
        key=base.relative_to(n.ROOT).as_posix()
        command=[sys.executable,'-B','-X','utf8','-m','unittest','discover','-s','.','-p','test_*.py','-q']
        if base==n.ROOT:command=[sys.executable,'-B','-X','utf8','frozen_study.py','tests']
        proc=subprocess.run(command,cwd=base,capture_output=True,timeout=175,encoding='utf8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        log=proc.stdout+'\n'+proc.stderr
        m=re.search(r'Ran (\d+) tests? in ',log)
        if not m or proc.returncode or not log.rstrip().endswith('OK'):
            print('failed',key,log[-970:]);return 2
        d[key]=int(m.group(1));print(key,d[key],flush=True)
    end=sum(d.values())
    print('passed',end)
    values=dict(files={p.relative_to(n.ROOT).as_posix():n.sha(p.read_bytes()) for base in folders for p in base.glob('test_*.py')},counts=d,total=end)
    (n.ROOT/'verification.json').write_text(json.dumps(values,sort_keys=True,indent=2)+'\n',encoding='utf8')
    return 0
if __name__=='__main__':sys.exit(run())

