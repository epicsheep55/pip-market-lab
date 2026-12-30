"""After unpacking Size-kit.zip run python -B verify_offline.py in this directory."""
from pathlib import Path
import sys,unittest,hashlib
from storage_proof import canonical,strict,BASE,bytesof,need,sha,dig
from summary import summary
import test_fit,test_storage

def check():
    lines=bytesof(BASE/'SHA256SUMS.txt').decode('ascii').splitlines()
    names=set()
    for line in lines:
        h,name=line.split('  ',1)
        need(Path(name).name==name and not name.startswith('.')and name not in names,'manifest')
        names.add(name)
        need(dig(BASE/name)==h,'altered file '+name)
    expected={'summary.py','test_fit.py','test_storage.py','verify_offline.py','Size.json',
       'Ticket.json','Storage.json','ticket-a.json','Plan.md','Fit.md','fit.py','boundary.py','storage_proof.py'}
    actual=bytesof(BASE/'Size.json')
    data=strict(actual)
    if data['through']=='b':expected.add('ticket-b.json')
    for size in (165,170):
        for ext in ('.start','.json'):
            n='reading-'+str(size)+ext
            if (BASE/n).exists():expected.add(n)
    need(names==expected,'unexpected file in manifest')
    need(not (BASE/'ticket-b.json').exists()or data['through']=='b','unexpected later period')
    need(canonical(summary(data['through']))==actual,'mismatch')
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(x)for x in (test_storage,test_fit))
    outcome=unittest.TextTestRunner(verbosity=0).run(suite)
    need(outcome.wasSuccessful(),'offline checks failed')
    print('Verified',len(names),'files and',len(data['profiles']['grid']),'size cases')
    print('Reviews',data['sets']['all']['n'],'with market strength',data['sets']['aligned']['n'])
    print('Size.json',sha(actual))
if __name__=='__main__':check()
