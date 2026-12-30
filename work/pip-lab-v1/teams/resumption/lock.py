"""PIP-54. Read-only pinning of the PIP-47 chain before importing its data reader."""
from datetime import UTC,datetime
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent/'extension_history'
HISTORY_CODE = '40f8e182fa8e2efd6c83b4b98a18b3769f60dd4ab5a75b5f7c72748d4afd1c6c'
HISTORY_RECEIPT = '185ec6266b995da4db04cdbf397831c7c925772f03ae6421a9c203fffead6355'
HISTORY_SEAL = 'e6c0bc98a7e8deab633b73a836dfb0ca44e229cb481cf2f652117bf073e2c27d'


def need(flag,why):
    if not flag:
        raise ValueError(why)


def sha(p):
    need(p.resolve()==p and p.is_file(),'file identity')
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def verify(file,expected,create=False):
    path = HERE/file
    if create and not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as f:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),sealed=expected),f,
                      allow_nan=False,sort_keys=True,indent=2)
            f.write('\n')
    need(json.loads(path.read_bytes())['sealed']==expected,'changed '+file)
    return sha(path)


def old_pins():
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode, 'Use Python 3.12 -B')
    pins={'Code.json':HISTORY_CODE,'seal.py':HISTORY_SEAL,'results/Receipt.json':HISTORY_RECEIPT}
    for file,value in pins.items():
        need(sha(OLD/file)==value,file)
    sys.path.insert(0,str(OLD))
    try:
        import seal
    finally:
        sys.path.pop(0)
    need(Path(seal.__file__)==OLD/'seal.py' and seal.sealed()==HISTORY_CODE,'original chain')
    receipt = json.loads((OLD/'results/Receipt.json').read_bytes())['sealed']
    need(receipt['source_seal']==HISTORY_CODE,'original source')
    for table in ('cases','trades','passive','gaps','windows'):
        file='results/'+table+'.csv'
        pins[file]=receipt['files'][table]['sha256']
        need(sha(OLD/file)==pins[file],'original '+table)
    pins['Design.json']=sha(OLD/'Design.json')
    pins['markets.py']=sha(OLD/'markets.py')
    return pins


def freeze(stage=None):
    plan = verify('Plan.json',dict(pip47=old_pins(),protocol=sha(HERE/'Protocol.md'),
                                   lock=sha(HERE/'lock.py')),stage=='plan')
    if stage=='plan':
        return plan
    return verify('Code.json',dict(plan=plan,files={f:sha(HERE/f) for f in
                  ('model.py','run.py','test_resume.py')}),stage=='code')


if __name__=='__main__':
    print(freeze(sys.argv[1] if len(sys.argv)>1 else None))
