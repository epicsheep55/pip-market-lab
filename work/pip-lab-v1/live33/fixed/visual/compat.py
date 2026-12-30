"""Unmodified trial02 dashboard test extraction in a disposable local fixture."""
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
LIVE=HERE.parents[1]


def check():
    test=run_path(str(LIVE/'visual_hotfix/isolate.py'))['test']
    test.__globals__.update(HERE=HERE,TRIAL=LIVE/'operator/trial02')
    code,trace=test(new=True,full=True)
    assert code==0 and 'Ran 37 tests' in trace and trace.endswith('OK'),trace
    print('PASS 37 unmodified trial02 offline display tests')


if __name__=='__main__':
    check()
