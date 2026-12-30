"""PIP-87. Retain the first copy and challenge it before applying the accounting fix."""
import difflib
import hashlib
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
FIRST = HERE.parent
PINS = {
    'Plan.md':'924fb68bb8f3da35f9bcabd7691d8cd37dfa70a67b728e3769dade17c8c3ea5c',
    'Rotation.txt':'f6d3930bb59254a2ce66e8a170e52397d149f32e2c2639080555761e777ff3b2',
    '../Versions.json':'ec92ec45475d62986080e2326f3b9ad8ad787e2bbc2c4749e57c3c14931d4bba',
    '../stage.py':'8789dfd496cfc9cfa5d8ec7c064ca7fcc0d741ecce916bf25502138068d10186',
    '../replay.py':'d2d2dabf7d6bbeb7ccff6726c576153d3d8bbfd4629f4ff61f2674d698f8dc10'
}


def main(mode):
    assert mode in ('seal','verify')
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2] == (3,12)
    for name,h in PINS.items():
        assert hashlib.sha256((HERE/name).read_bytes()).hexdigest()==h, name
    old=runpy.run_path(str(FIRST/'stage.py'))
    old['run']('verify')
    get,sha,canon=old['get'],old['sha'],old['canon']
    assert sha(get(HERE/'Design.json'))=='1d3c177b7aaa5a40eab6665c8d942d52791564b5d12a360f3ab29ef8d31dcc84'
    before=old['base']()
    create=old['create']
    create.__globals__['HERE']=HERE
    def match(path,data,write='seal'):
        if mode==write:create(path,data)
        assert get(path)==data,path
    design=canon(dict(pinned=PINS,script=sha(get(HERE/'seal.py')),trial=old['PIN']))
    match(HERE/'Design.json',design,'challenge')
    original=old['BASE']
    source,unit=old['SOURCES'],old['ST']
    first=FIRST/'scratch'
    changes=tuple([old['CLOCK'],source,old['CT'],unit])
    addition=get(HERE/'Rotation.txt')
    amended=get(first/unit)+addition
    def stage(name,keys,src,which):
        dst=HERE/name/'scratch'
        match(dst.parent/'offline.py',get(FIRST/'offline.py'),which)
        files={}
        for key in sorted(set(before)|set(keys)):
            data=src(key) if key in keys else get(original/key)
            match(dst/key,data,which)
            files[key]=sha(data)
        assert {p.relative_to(dst).as_posix() for p in dst.rglob('*') if p.is_file()}==set(files)
        assert {k for k,v in files.items() if before.get(k)!=v}==set(keys)
        return files
    challenge=stage('first',changes,lambda k:amended if k==unit else get(first/k),'challenge')
    print('Design',sha(design))
    if mode=='challenge':return
    failed=get(HERE/'Challenge.txt').decode('utf-8-sig').splitlines()
    first_run=json.loads(failed[0])
    assert (first_run['tests'],first_run['failed'],first_run['errors'],first_run['denied'])==(13,2,0,0)
    assert len(failed)==3 and all('test_first_flow_response_' in f for f in failed[1:])
    old_line=b'attempted = set(mints).union(watch, top_quotes, quiet, flow_ids)'
    new_line=b'attempted = set(mints).union(watch, top_quotes, quiet, flow_ids, observed)'
    assert get(first/source).count(old_line)==1
    fix=get(first/source).replace(old_line,new_line)
    def changed(key):
        if key==unit:return amended
        if key==source:return fix
        return get(first/key)
    out={}
    for name,paths in dict(old['SPLIT'],both=changes).items():
        dst='' if name=='both' else name
        files=stage(dst,paths,changed,'seal')
        old['diff'].__globals__['STAGE']=HERE/dst/'scratch'
        patch=old['diff'](paths)
        manifest=canon(files)
        match(HERE/(name+'.diff'),patch)
        match(HERE/(name+'.json'),manifest)
        out[name]=dict(changes=paths,manifest=sha(manifest),diff=sha(patch))
    for ext in ('.diff','.json'):
        assert get(HERE/('clock'+ext))==get(FIRST/('clock'+ext))
    revised=''.join(line for k in (source,unit) for line in difflib.unified_diff(
        get(first/k).decode().splitlines(True),changed(k).decode().splitlines(True),'a/'+k,'b/'+k))
    match(HERE/'increment.diff',revised.encode())
    replay=runpy.run_path(str(FIRST/'replay.py'))['compare']
    # Keep the loader's dataclasses registered via this script's module.
    replay.__globals__['__name__']=__name__
    replay.__globals__['HERE']=HERE
    # Preserve the original control, with both test files present. Its production
    # code is still the unchanged Trial-3 copy.
    stage('control',(old['CT'],unit),changed,'seal')
    results=canon(replay())
    # All measured outcomes must equal the prior replay. The production file
    # digest must differ in exactly the two copies with the accounting change.
    expected=json.loads(get(FIRST/'Replay.json'))
    for branch in ('sources','both'):
        assert expected['results'][branch]['files'][source]==sha(get(first/source))
        expected['results'][branch]['files'][source]=sha(fix)
    assert results==canon(expected)
    match(HERE/'Replay.json',results)
    versions=canon(dict(checker=sha(get(HERE/'finish.py')),branches=out,design=sha(design),challenge=sha(canon(challenge)),
                  challenge_result=sha(get(HERE/'Challenge.txt')),replay=sha(results),
                  increment=sha(revised.encode()),before=old['PIN'],offline=old['OFFLINE']))
    match(HERE/'Versions.json',versions)
    print('Revised versions',sha(versions))
    print('Combined',out['both']['manifest'])


if __name__=='__main__':main(sys.argv[1])
