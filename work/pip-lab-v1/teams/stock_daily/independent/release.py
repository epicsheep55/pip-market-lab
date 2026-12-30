"""Manually requested local replay of a pinned source, followed by pinned comparison."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from challenge import SCOPE
from verify import *
from subprocess import run as execute, DEVNULL

RISK = 'f1fdb7160c7bc00279fbe31e329e6065a8a46620be78158cc24937b7dcdcb4ed'
TOOLS = {
    'riskcompare.py': '254b0933e19b7dda96cc251487235718d7ee8bc270f3cc67a242d53eb6e7c65e',
    'Proof.md': 'b492395398ff1bbe655d56b5aee0ea25f826b79a39df695b37533b17572b0a02',
    'DrawdownSeal.json':RISK,
    'Before.json':SCOPE,
    'Challenge.json':'36e3ce010e4a0a64010adbc09b3a608c3d068147f33ebe86421c0a57edc359ea',
    'CalendarProof.json':'76f955e30a74e5565812ca596560fadff17e3bd226af5447cc1e057e85e30bf7'
}


def checked():
    for src, target in TOOLS.items():
        need(digest((ROOT/src).read_bytes()) == target,'release input '+src)
    need(json.loads((ROOT/'CalendarProof.json').read_bytes())['validator'] ==
         digest((ROOT/'calendar_verify.py').read_bytes()),'date proof')
    risk = json.loads((ROOT/'DrawdownSeal.json').read_bytes())
    for f,h in risk['files'].items():
        need(digest((ROOT/f).read_bytes()) == h,'risk dependency')
    audit(SCOPE)


def call(name,*args):
    checked()
    execute([sys.executable,'-B','-I','-S',str(ROOT/name),*map(str,args)],
            check=True, stdin=DEVNULL, cwd=ROOT)


def read(label, csvpath, archive_pin, cutoff):
    need(basename(label).stem == label, 'scope')
    p = Path(csvpath).absolute()
    call('verify.py','replay',SCOPE,label,p,archive_pin,cutoff)
    call('losses.py','replay',RISK,label+'Risk',p,archive_pin,cutoff)


def compare_files(label, own, ownrisk, daily_path, daily_pin, study_path, study_pin, risk_path, risk_pin):
    references = [Path(s).absolute() for s in (daily_path,study_path,risk_path)]
    for p, h in zip(references,[daily_pin,study_pin,risk_pin]):
        open_doc(p,h)
    call('verify.py','compare',SCOPE,label,own,references[0],daily_pin,references[1],study_pin,label+'Match')
    call('riskcompare.py',label+'Risk',ownrisk,references[2],risk_pin,label+'RiskMatch')
    challenged = open_doc(basename(label),own)
    need(challenged['preflight'] == SCOPE,'preflight')
    supplement = open_doc(basename(label+'Risk'),ownrisk)
    need(supplement['seal'] == RISK and supplement['prices'] == challenged['source']
         and supplement['as_of'] == challenged['as_of'],'risk source')
    results = {}
    for part in ('','Risk','Match','RiskMatch'):
        results[label+part] = digest(basename(label+part).read_bytes())
    packet = dict(checked=TOOLS, independent=results, script=digest(Path(__file__).read_bytes()),
                  archive=challenged['source'],as_of=challenged['as_of'],
                  primary=dict(scan=daily_pin,months=study_pin,loss=risk_pin))
    print('proof',save(basename(label+'Proof'),encode(packet)))


if __name__ == '__main__':
    method,*args=sys.argv[1:]
    if method == 'preflight' and not args:
        checked()
        print('local checks passed')
    elif method == 'read':
        read(*args)
    elif method == 'compare':
        compare_files(*args)
    else:
        raise ValueError('manual stage required')
