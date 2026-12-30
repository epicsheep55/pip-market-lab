"""Check the aggregate report using Python 3.11 or later. No external connections."""
import io,hashlib,json,pathlib,sys,unittest
root=pathlib.Path(__file__).resolve().parent
def check(k):
    if not k:raise ValueError('Invalid aggregate comparison')
def safe(name):
    p=root/name
    check(p.resolve()==p and p.is_file()and p.stat().st_size<250000)
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
    names=('Counts.json','Scope.md','Source.json','causes.py','check.py','test_reasons.py')
    checks=''.join(sha(safe(n))+'  '+n+'\n'for n in names).encode()
    check(safe('SHA256SUMS')==checks)
    z=json.loads(safe('Counts.json'));base=json.loads(safe('Source.json'))
    check(sha(safe('Source.json'))==z['source'])
    sys.path.insert(0,str(root))
    import causes as c
    check(base['pin']==c.LOCK and base['complete']is True)
    check(z['through']in c.HOURS and z['through']==base['h'])
    c.verify(z,base)
    import test_reasons
    s=unittest.defaultTestLoader.loadTestsFromModule(test_reasons)
    result=unittest.TextTestRunner(stream=io.StringIO()).run(s)
    check(result.testsRun==6 and result.wasSuccessful())
    print('Verified totals, subsets and six tests. Window in hours',z['through'])
    for area in ('whole','pool'):
        d=z[area]
        print(area,'reviews',d['n'],'cost stops',d['reason']['cost'],'with 95% recovery at modeled fees',d['test']['allowance'],'positive right away',d['test']['gain'])
if __name__=='__main__':main()
