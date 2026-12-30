"""Unpack the offline kit and run python -B verify.py with Python 3.11 or later."""
from pathlib import Path
import hashlib,json,re,sys,tempfile,subprocess,unittest
D=Path(__file__).resolve().parent
PIN='713be91c9e216e2ad301745edb15a076308fd8e2d84a89f91bb1989833717e82'
def require(c,name):
    if not c:raise ValueError(name)
def read(n):
    p=D/n
    require(p.resolve()==p and p.is_file()and p.stat().st_size<20_000_000,'file')
    return p.read_bytes()
def inventory():
    names=set()
    for line in read('SHA256SUMS.txt').decode('ascii').splitlines():
        h,f=line.split('  ',1)
        require(re.fullmatch('[a-zA-Z0-9_-]+[.][a-z]{2,4}',f)and f not in names,'name')
        require(hashlib.sha256(read(f)).hexdigest()==h,'changed '+f)
        names.add(f)
    lock=json.loads(read('Frozen.json'))
    require(hashlib.sha256(read('Frozen.json')).hexdigest()==PIN,'research protocol')
    period='b'if 'exits-b.json'in names else'a'
    expect={'verify.py','Frozen.json','Exits.json',*lock['files']}
    for k in ('ab'if period=='b'else'a'):
        expect.update(['prices-'+k+'.json','exits-'+k+'.json'])
        for label in ('Freenet','JOB','TAPP','SOLC'):
            if json.loads(read('prices-'+k+'.json'))['sources'][k+label]['status']=='ok':
                expect.add(k+'-'+label+'.json')
    require(names==expect,'inventory')
    require({p.name for p in D.iterdir()if p.is_file()}==expect|{'SHA256SUMS.txt'},'use a separate folder')
    return names,period
def main():
    names,period=inventory()
    if len(D.parents)<3:
        with tempfile.TemporaryDirectory(prefix='exit-verify-')as path:
            other=Path(path)/'offline'/'report'/'check'
            other.mkdir(parents=True)
            for name in names|{'SHA256SUMS.txt'}:(other/name).write_bytes(read(name))
            subprocess.run([sys.executable,'-B','verify.py'],cwd=other,check=True)
            return
    from evaluate import release,encode
    import test_exits
    for k in ('ab'if period=='b'else'a'):
        data=release(PIN,k)
        original=read('exits-'+k+'.json')
        require(encode(data)==original,'outcome changed')
        if k=='a':a=data['records']
        if k=='b':
            require([v for v in data['records']if v['part']=='a']==a,'initial entries changed')
    require(original==read('Exits.json'),'report data')
    results=unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromModule(test_exits))
    require(results.wasSuccessful(),'tests')
    ready=sum(x['status']=='ready'for x in data['records'])
    print('Verified',len(names),'files,',len(data['records']),'original entries and',8*ready,'exit comparisons')
    print(results.testsRun,'tests passed. No wallet or network access.')
if __name__=='__main__':main()
