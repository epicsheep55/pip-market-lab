"""Validate the sealed study, adversarial tests and the independent reproduction."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def verify():
    for line in (HERE/'SHA256SUMS').read_text(encoding='ascii').splitlines():
        expected,name = line.split('  ',1)
        if sha256((HERE/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Changed PIP-33 file '+name)
    for script in ('study.py','audit.py','test_study.py','critic/review.py','critic/compare.py'):
        subprocess.run([sys.executable, '-B',str(HERE/script)], check=True,
                       stdout=subprocess.DEVNULL if script=='audit.py' else None)
    critic = json.loads((HERE/'critic/counts.json').read_bytes())['dec24']['challenge']
    followup = json.loads((HERE/'diagnostic.json').read_bytes())
    if followup['positive_mints']!=critic['unique_positive_mints']:
        raise ValueError('Distinct positive tag mismatch')
    for venue,groups in followup['cross_tab'].items():
        for quote,cell in groups.items():
            tab = critic['cross_table'][venue+'_'+quote.replace('wSOL','WSOL')]
            if [cell[k] for k in ('rows','mints','cycles','tagged')] != [
                tab[k] for k in ('n','mints','cycles','yes')]:
                raise ValueError('Coarse label mismatch')
    print('PIP-33 matched both readers, tests, sealed archives and receipts.')


if __name__ == '__main__':
    verify()
