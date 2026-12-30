"""Exercise a dated edition on isolated local files without contacting a price service."""
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from hashlib import sha256
import sys, re, json, runpy

HERE=Path(__file__).resolve().parent
ROAD=HERE.parent/'roadmap'
V=runpy.run_path(str(HERE.parents[1]/'visual/dec31bars/check.py'))
B=runpy.run_path(str(ROAD/'build.py'))
QA=V['qa']

def exercise(w,tmp,out,doc,calendar,m):
    b=QA['browser'](str(tmp/('blank-'+str(w))))
    try:
        log=V['exercise'](b,out,w,doc,[],m)
        assert '147 had already expired' in log['panels']['amount-steps']
        assert '$7.9554' in log['panels']['amount-steps']
        assert '$2,677.06' in log['panels']['later-stock']
        assert '11 of 72' in log['panels']['income-evidence'] and 'Of 48 starts' in log['panels']['income-evidence']
        assert b.evaluate("document.querySelectorAll('a[href$=\"/Starts.html\"]').length")==2
        assert b.evaluate("document.querySelector('#team-review a:last-child').textContent").strip().startswith('10 team reports')
        assert b.evaluate("document.querySelector('#team-review a:last-child').href").endswith('/sprint50/operator/Outcomes.md')
        V['screen'](b,out,log,'timing','#amount-steps')
        V['screen'](b,out,log,'growth','#income-evidence')
        b.allowed={doc.as_uri(),calendar.as_uri()}
        for via,sel in [(True,'#team-review a:first-child'),(False,'#income-evidence a[href$="/Starts.html"]')]:
            if not via and not b.evaluate("document.querySelector('#income-evidence').open"):
                V['click'](b,'#income-evidence summary')
                V['settle'](b)
            V['click'](b,sel,keyboard=via)
            V['ready'](b,calendar.as_uri())
            assert b.evaluate("document.querySelector('#calendar [aria-pressed=true]').dataset.index")=='71'
            assert b.evaluate("document.body.innerText.includes('$35,797.02')")
            QA['common']['step'](b,-1,doc.as_uri())
            assert b.evaluate("document.querySelectorAll('#nav button').length")==6
            log['links'].append(sel)
        b.check()
        assert not b.events['Page.windowOpen'] and not b.events['Network.loadingFailed']
        assert not any(e['type'] in ('assert','error') for e in b.events['Runtime.consoleAPICalled'])
        return log
    finally:
        b.close()

def run(tag,h):
    assert re.fullmatch('dec31[a-z]{1,3}',tag) and re.fullmatch('[a-f0-9]{64}',h)
    src=ROAD/tag
    raw=(src/'Roadmap.html').read_bytes()
    data=B['load'](src/'Evidence.json')
    a=data['progress31']
    assert a['id']==tag and h==sha256(raw).hexdigest() and raw==B['make'](data,True)
    assert B['validate'](raw)['gates_unchanged']
    _,model=V['baseline'](raw,h)
    V['EXPECTED']['dec31-study']=[('Taiwan closes',a['closes'],10),('US readings',a['readings'],2),
                               ('News pair',a['news'],1),('Fixed stocks',a['fixed'],4)]
    cal=(B['ROOT']/'outputs/Pip-Pulse/Starts.html').read_bytes()
    assert sha256(cal).hexdigest()==a['sprint']['calendar']
    out=Path(mkdtemp(prefix='qa-'+tag+'-',dir=HERE))
    print(out.name,flush=True)
    d=dict(sha256=h,edition=tag,widths=V['WIDTHS'],status='incomplete',tests=[],expected=V['EXPECTED'])
    try:
        with TemporaryDirectory() as td:
            tmp=Path(td)
            f=tmp/'Pip-Strategies/Roadmap.html'
            f.parent.mkdir()
            f.write_bytes(raw)
            c=tmp/'Pip-Pulse/Starts.html'
            c.parent.mkdir()
            c.write_bytes(cal)
            for w in (390,1366):
                d['tests'].append(exercise(w,tmp,out,f,c,model))
                print(w,'passed',flush=True)
        assert (src/'Roadmap.html').read_bytes()==raw
        d['status']='passed'
    except Exception as exc:
        d['error']=str(exc)[:480]
        raise
    finally:
        with (out/'Checks.json').open('x',encoding='utf8') as file:
            file.write(json.dumps(d,indent=1,ensure_ascii=False)+'\n')
    print(len(d['widths']),'widths,',sum(len(x) for x in V['EXPECTED'].values()),'measures')
if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    run(*sys.argv[1:])
