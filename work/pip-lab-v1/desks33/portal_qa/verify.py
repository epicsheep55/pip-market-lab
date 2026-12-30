"""Python 3.12 -B -I -S desks33/portal_qa/verify.py [../../outputs/Pip-Desk]"""
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from struct import unpack
from tempfile import mkdtemp
import argparse
import json

HERE=Path(__file__).resolve().parent
DRAFT=HERE.parent/'operator/portal/draft'
NAMES=('Pip','Stocks','Holdings','Participation')


def load(key):
    return run_path(str(HERE/key))


def inputs(folder):
    paths={key:folder/(key+'.html') for key in NAMES}
    for path in paths.values():
        assert not path.is_symlink() and path.resolve().parent==folder
        assert path.is_file() and path.stat().st_size<32_000_000
    return {key:sha256(path.read_bytes()).hexdigest() for key,path in paths.items()}


def snapshot(save,data,filename):
    (save/filename).write_bytes((json.dumps(data,indent=2,sort_keys=True,ensure_ascii=False)+'\n').encode('utf8'))


def run(folder=DRAFT):
    assert __debug__
    folder=Path(folder)
    if str(folder).startswith(('\\\\','//')) or '://' in str(folder):
        raise ValueError('Use a local report folder')
    folder=folder.resolve(strict=True)
    assert folder.is_dir() and not str(folder).startswith(('\\\\','//'))
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert len(owners)==3 and {r['id'] for r in owners}=={'visual','precision','critic'}
    assert all((HERE/r['file']).is_file() and r['task'] for r in owners)
    receipts=HERE/'receipts'
    receipts.mkdir(exist_ok=True)
    now=datetime.now(timezone.utc)
    save=Path(mkdtemp(dir=receipts,prefix=now.strftime('%Y%m%d-%H%M%S-')))
    mode='draft' if folder==DRAFT else 'selected'
    info={'utc':now.isoformat(timespec='seconds'),'mode':mode,'checked':[]}
    test_files=['verify.py','browser.py','browser_checks.py','history_checks.py','precision/verify.py',
                'critic/verify.py','critic/history_adverse.py','critic/adverse.py','Owners.json']
    info['review_hashes']={name:sha256((HERE/name).read_bytes()).hexdigest() for name in test_files}
    print('Receipt',save.relative_to(HERE).as_posix(),flush=True)
    step='input checks'
    try:
        info['sha256']=inputs(folder)
        step='content policies and links'
        info['policies']=load('critic/verify.py')['run'](folder)
        step='independent mutations'
        info['adverse']=load('critic/adverse.py')['run'](folder)
        info['history_adverse']=load('critic/history_adverse.py')['run'](folder)
        assert info['adverse']['rejected']>=40
        assert info['history_adverse']['total']>=47
        assert info['history_adverse']['page_sha256']==info['sha256']['Pip']
        step='independent data and calculator expectations'
        info['expectations']=load('precision/verify.py')['run'](folder)
        assert tuple(info['expectations']['stocks']['manufacturing_under'])==(12,0,8,4)
        assert info['expectations']['holdings']['both']==2063
        assert info['expectations']['participation']['stop_five'][1]=='11.76'
        test=load('browser_checks.py')
        info['widths']=test['WIDTHS']
        step='same-document navigation and keyboard skip regression'
        history=load('history_checks.py')
        info['original_skip_issue']=history['original']()
        info['history']=history['run'](folder)
        assert sum(case['traversals'] for case in info['history'])==56
        print('PASS. 56 history traversals in native and simulated fallback modes, 87 rejected variants.',flush=True)
        for key in NAMES[1:]:
            for width in (390,1366):
                step=key+' '+str(width)+' CSS px'
                assert inputs(folder)==info['sha256'],'Input changed during verification. Start a new run.'
                result=test['run_one'](folder,save,width,key)
                assert len(result['route'])==11 and len(result['forms'])==6
                assert result['control_check'] and result['forms']['back']['restored']
                assert not any(result[k] for k in ('external_requests','console_errors','failed_requests'))
                for name,signature in result['captures'].items():
                    image=(save/name).read_bytes()
                    assert sha256(image).hexdigest()==signature
                    assert unpack('>I',image[16:20])[0]==width
                info['checked'].append(result)
                print(key,width,'PASS',flush=True)
        step='final file consistency'
        assert inputs(folder)==info['sha256'],'Input changed before completion. Start a new run.'
        assert all(sha256((HERE/k).read_bytes()).hexdigest()==v for k,v in info['review_hashes'].items()),'Verifier changed during this run.'
        assert len(info['checked'])==6
        info['status']='passed'
        snapshot(save,info,'Receipt.json')
        print('PASS. Six full navigation routes. No external page requests or console errors.')
    except Exception as error:
        info['status']='incomplete'
        info['stage']=step
        info['error_type']=type(error).__name__
        snapshot(save,info,'Incomplete.json')
        raise
    return info


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Validate three Pip satellite pages and their trips through the local portal.')
    parser.add_argument('folder',nargs='?',default=DRAFT,type=Path,help='Folder containing Pip, Stocks, Holdings and Participation HTML files')
    run(parser.parse_args().folder)
