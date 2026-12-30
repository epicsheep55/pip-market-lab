"""Read-only release and navigation evidence checks. Python 3.12 -B -I -S."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from struct import unpack
import json
import sys

HERE=Path(__file__).resolve().parent
SAMPLE=HERE/'runs/20261230-165652-fixture-80odxmns/Receipt.json'
SCREEN_IDS=['Pip','Stocks','Holdings','Participation']


def load(file):
    return run_path(str(HERE/file))


def digest(raw):
    return sha256(raw).hexdigest()


def receipt(path,artifacts,pulse):
    evidence=json.loads(path.read_bytes())
    assert evidence['status']=='passed'
    assert evidence['hashes']=={k:digest(v) for k,v in {**artifacts,'Pulse.html':pulse}.items()}
    assert len(evidence['widths'])==25 and min(evidence['widths'])==320 and max(evidence['widths'])==1920
    assert [r['width'] for r in evidence['tests']]==[390,1366]
    for case in evidence['tests']:
        assert case['tabs']==['stocks','news','crypto','property','income','lab','teams','overview']
        assert case['reopened']==SCREEN_IDS and case['related']==SCREEN_IDS[1:]
        assert case['failed_requests']==case['console_errors']==case['external_requests']==0
        names=SCREEN_IDS+([] if evidence['mode']=='fixture' else ['Pulse'])
        assert set(case['screens'])=={n+'-'+str(case['width'])+'.png' for n in names}
        for name,sha in case['screens'].items():
            frame=(path.parent/name).read_bytes()
            assert digest(frame)==sha and unpack('>I',frame[16:20])[0]==case['width']
    return evidence


def run(folder=None):
    assert __debug__
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert len(owners)==3 and {o['id'] for o in owners}=={'visual','precision','critic'}
    assert all(o['task'] and (HERE/o['file']).is_file() for o in owners)
    adapter=load('wrap.py')
    artifacts=adapter['pages']()
    assert len(artifacts)==4 and set(artifacts)=={n+'.html' for n in SCREEN_IDS}
    assert artifacts==adapter['pages']()
    assert all(type(v) is bytes and v.count(adapter['LINK'].encode())==1 for v in artifacts.values())
    independent=load('precision/verify.py')['run'](artifacts)
    assert independent==dict(links=4,tabs=8,reviews=20,events=24,stocks=11624,holdings=9815,sibling_links=15)
    links=load('precision/links.py')['audit'](artifacts)
    sizes=links['unique']
    assert sizes==dict(anchor=57,sibling=5,operator=1,strategies=4,evidence=41,external=30)
    assert links['operator_required']==['Pulse.html'] and links['missing_local']==[]
    assert not links['external_checked']
    bad=load('precision/challenge.py')['run'](artifacts)
    assert bad==dict(page_mutations=22,invalid_targets=13)
    critic=load('critic/verify.py')['run'](artifacts)
    assert (critic['programs'],critic['inert_packets'],critic['additional_css_grants'],critic['rejected'])==(8,3,3,50)
    destination=load('critic/pulse_cases.py')['run']()
    assert destination['accepted']>=6 and destination['rejected']>=32
    # Reading the static receipt is portable. Real-browser replay is an explicit separate command.
    prior=receipt(SAMPLE,artifacts,load_fixture())
    assert prior['policies']==critic and prior['mode']=='fixture'
    keyboard=json.loads((HERE/'Keyboard.json').read_bytes())
    assert keyboard['sha256']=={k:digest(v) for k,v in artifacts.items()}
    assert keyboard['visible_focus'] and keyboard['destination']=='fixture'
    assert len(keyboard['tests'])==16 and all(1<=t['tab_presses']<=15 for t in keyboard['tests'])
    assert {(t['page'],t['scripts'],t['width']) for t in keyboard['tests']}=={
        (key,mode,width) for key in artifacts for mode in (True,False) for width in (320,1366)}
    result=dict(wrapper_hashes={k:digest(v) for k,v in artifacts.items()},links=sizes,coverage=independent,
                script_checks=critic['programs'],screens=8,geometry_widths=25,keyboard_tests=16,negative_cases=bad['page_mutations']+
                bad['invalid_targets']+critic['rejected']+destination['rejected'],destination='fixture')
    if folder is not None:
        if str(folder).startswith(('\\\\','//')) or '://' in str(folder):
            raise ValueError('Use a local report directory')
        folder=Path(folder).resolve(strict=True)
        assert folder.is_dir() and not str(folder).startswith(('\\\\','//'))
        for name,body in artifacts.items():
            file=folder/name
            assert not file.is_symlink() and file.read_bytes()==body,name
        file=folder/'Pulse.html'
        assert file.is_file() and not file.is_symlink()
        target=file.read_bytes()
        load('critic/pulse.py')['run'](target)
        result.update(destination='operator page, static check',pulse_sha256=digest(target))
    return result


def load_fixture():
    # The browser driver is Windows-only. Read its constant without importing the driver.
    import ast
    tree=ast.parse((HERE/'browser_checks.py').read_text(encoding='utf8'))
    return ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and
                          len(n.targets)==1 and getattr(n.targets[0],'id',None)=='FIXTURE'))


if __name__=='__main__':
    if len(sys.argv)>2:raise SystemExit('Expected at most one local release folder')
    print(json.dumps(run(*sys.argv[1:]),sort_keys=True))
