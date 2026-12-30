"""Unpack the Path kit and run python -B verify_paths.py offline."""
from pathlib import Path
import hashlib
ROOT=Path(__file__).resolve().parent

def test_files():
    seen=set()
    for entry in (ROOT/'SHA256SUMS.txt').read_text(encoding='ascii').splitlines():
        sig,name=entry.split('  ',1)
        file=ROOT/name
        if file.parent!=ROOT or file!=file.resolve()or name in seen or len(sig)!=64 or not file.is_file():
            raise ValueError('inventory')
        if hashlib.sha256(file.read_bytes()).hexdigest()!=sig:raise ValueError('changed '+name)
        seen.add(name)
    return seen
def verify():
    files=test_files()
    from constraint import payload,PLAN,digest,LOCAL,report,enrich,data,value,require,SERIES,constants
    require(LOCAL,'run from the extracted kit')
    shown=payload(ROOT/'Paths.json')
    pin=digest(PLAN)
    end=shown['last']
    require(shown['pin']==pin and end in SERIES,'method')
    expected=set(constants()['files'])|{'Paths.json','2a.json','Choice.json','verify_paths.py','Readme.md'}
    for n in SERIES:
        if n<=end:
            expected.update({str(n)+'a.json',str(n)+'b.json',f'opened-{n}.json',f'closed-{n}.json'})
    require(files==expected,'check files')
    check=enrich(report(end,pin))
    require(value(check)==data(ROOT/'Paths.json'),'different result')
    print('Verified',len(files),'files,',len(shown['series']),'pairs and',len(shown['comparisons']),'scenarios')
    print('Integer checks',check['checked'])
    print('Primary',check['totals'][0]['methods']['screen']['paired'],'matched of',3*len(shown['series']))
    import unittest,test_order,test_oracle
    test=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m)for m in (test_order,test_oracle))
    require(unittest.TextTestRunner(verbosity=0).run(test).wasSuccessful(),'unit tests')
if __name__=='__main__':verify()
