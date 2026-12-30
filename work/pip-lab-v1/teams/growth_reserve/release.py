"""Local immutable input, model and result receipts for PIP-251."""
from __future__ import annotations
import csv, hashlib, io, json, platform, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parent.parent
OLD = HERE.parent/'one_portfolio'
FILES = [HERE/'Plan.md', HERE/'release.py', LAB/'multi_asset/Adjusted.csv',
         LAB/'multi_asset/Source.md', LAB/'three_places/Source.json',
         *(LAB/'three_places'/kind/(coin+'.csv') for kind in ('prices','support') for coin in ('BTC','ETH')),
         *(OLD/p for p in ('inputs.py','Plan.md','Score.json','Daily.csv','Summary.csv','Months.csv',
              'rolling/Receipt.json','rolling/Months.csv','rolling/Comparison.csv','independent/Review.md'))]
MODEL = [HERE/name for name in ('study.py', 'test_study.py', 'summary.py')]
OUTPUTS = [HERE/name for name in ('Monthly.csv','Runs.csv','Findings.json','Resets.csv','Yearly.csv')]

def require(cond, message):
    if not cond:
        raise ValueError(message)

def digest(files):
    return {f.relative_to(LAB).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in files}

def read(name):
    return json.loads((HERE/name).read_text('utf-8'))

def document(name, contents):
    body = json.dumps(contents,indent=2,ensure_ascii=True,sort_keys=True,allow_nan=False)+'\n'
    with (HERE/name).open('x',encoding='utf-8',newline='') as out:
        out.write(body)

def save(name, files, note):
    document(name, dict(utc=datetime.now(timezone.utc).isoformat(timespec='seconds'), note=note, 
                        python=platform.python_version(),sha256=digest(files)))

def verify(name, files):
    require(digest(files) == read(name)['sha256'], 'changed input or code in '+name)

def inputs():
    now = digest(FILES)
    src = json.loads((OLD/'Score.json').read_bytes())['source']
    require(src == json.loads((OLD/'rolling/Receipt.json').read_bytes())['source'], 'source versions')
    require(src['source']=='ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8',
            'coin archive version')
    require(src['stock']=='09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58',
            'stock archive version')
    require(src['stock']==now['multi_asset/Adjusted.csv'] and
            src['source']==now['three_places/Source.json'], 'source hash')
    for f,sha in src['files'].items():
        require(now['three_places/'+f]==sha,'coin pair '+f)
    for p in ('Score.json','rolling/Receipt.json'):
        d = OLD/p
        require(digest([d.parent/'Months.csv']).popitem()[1]==
                json.loads(d.read_bytes())['files']['Months.csv'], 'control monthly hash')

def run(key):
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode, 'Python 3.12 -B required')
    inputs()
    if key=='plan':
        return save('Lock.json',FILES,'Frozen design and sources. Prior PIP-240 results disclosed.')
    verify('Lock.json',FILES)
    code = [*MODEL,HERE/'Lock.json']
    if key=='seal':
        return save('Model.json',code,'Frozen before first PIP-251 score.')
    verify('Model.json',code)
    require(key in ('score','verify'),'choose plan, seal, score or verify')
    if key=='score':
        require(all(not f.exists() for f in OUTPUTS), 'retain the prior run')
    sys.path.insert(0,str(HERE))
    import study, summary, test_study
    test_study.run()
    months,runs,resets=study.replay()
    report,years=summary.summarize(months,runs,resets)
    for file,rows in zip(OUTPUTS,[months,runs,report,resets,years],strict=True):
        if file.suffix=='.csv':
            out = io.StringIO(newline='')
            writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)
            payload=out.getvalue()
        else:
            payload=json.dumps(rows,indent=2,ensure_ascii=True,allow_nan=False)+'\n'
        if key=='score':
            with file.open('x',encoding='utf-8',newline='') as handle:
                handle.write(payload)
        else:
            require(file.read_bytes()==payload.encode(),'replay mismatch '+file.name)
    print('Accounts',len(runs),'months',len(months),'resets',len(resets),'checks',len(years))
    outputs=[*OUTPUTS,HERE/'Model.json']
    if key=='score':
        save('Receipt.json',outputs,'PIP-251 quarterly results. All amounts illustrative only.')
    else:
        verify('Receipt.json',outputs)
        print('All locked files and results match.')

if __name__=='__main__':
    run(sys.argv[1])
