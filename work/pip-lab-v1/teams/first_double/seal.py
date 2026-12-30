import datetime, hashlib, json, sys
from pathlib import Path
assert sys.version_info[:2] == (3, 12) and __debug__
p = Path(__file__).resolve().parent
names = """Plan.md
seal.py
../december_three/Register.csv
../monthly_test/Factors.csv
../monthly_test/Yields.csv
../monthly_test/cash_dates/Action.csv
../monthly_test/cash_dates/Coverage.csv
../monthly_test/Reconcile.csv
../monthly_test/Settlement.csv
../article_extension/Selection.csv
../article_extension/Funds.csv
../article_extension/Dividends.csv
../carry_through_nov/Marks.csv
../carry_through_nov/Funds.csv
../carry_through_nov/crosscheck/Marks.csv
../carry_through_nov/capital/Events.csv
../carry_through_nov/Months.csv""".splitlines()
def digest(name):
    return hashlib.sha256((p/name).read_bytes()).hexdigest()
def check(name):
    for fn, h in json.loads((p/name).read_text(encoding='utf8'))['files'].items():
        if digest(fn)!=h:
            raise ValueError(f'Digest mismatch for {fn}')
def seal(name, files):
    content = {'utc':datetime.datetime.now(datetime.UTC).isoformat(),'files':{n:digest(n) for n in files}}
    with (p/name).open('xb') as handle:
        handle.write((json.dumps(content, indent=2)+'\n').encode())
if __name__=='__main__':
    if sys.argv[1:]==['design']:
        seal('Freeze.json', names)
    elif sys.argv[1:]==['score']:
        check('Freeze.json')
        seal('ScoreLock.json', ['Freeze.json','study.py'])
    else:
        check('Freeze.json')
        check('ScoreLock.json')
