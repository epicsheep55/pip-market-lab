"""Portable, read-only checks. Use baseline.py, replay.py and lifecycle.py to rerun offline Chrome."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from struct import unpack
import json

HERE=Path(__file__).resolve().parent


def receipt(name):
    return json.loads((HERE/name).read_bytes())


def load(module):
    return run_path(str(HERE/module))


def verify():
    assert __debug__
    owners=receipt('Owners.json')
    assert len(owners)==3 and {r['id'] for r in owners}=={'visual','precision','critic'}
    assert all((HERE/r['file']).is_file() and r['task'] for r in owners)
    src=load('checks.py')
    src['pinned']()
    src['source_totals']()
    expected=load('precision/verify.py')['run']()
    assert expected==dict(stocks=19,holdings=12,participation=19,anchors=3)
    review=load('critic/review.py')['run']()
    assert review['rejected']>=18 and review['modeled_traces']>=18
    raw,now=receipt('Baseline.json'),receipt('Result.json')
    assert raw['release']==now['release']==src['HASH']
    assert now['staged']==review['candidate_sha256'] and now['inline']==review['csp']
    assert len(now['widths'])==21 and min(now['widths'])==320 and max(now['widths'])==1920
    assert len(raw['checks'])==len(now['checks'])==2
    titles={
        'Stocks':('11,624','12'),
        'Holdings':('9,815 matching securities','1 matching securities'),
        'Participation':('$58.80','$63.70')}
    for width,old,new in zip((390,1366),raw['checks'],now['checks'],strict=True):
        assert old['width']==new['width']==width and old['route']==new['route'] and len(new['route'])==3
        assert not any(x[k] for x in [old,new] for k in ['external_requests','console_errors'])
        assert len(old['checks'])==3 and len(new['checks'])==9
        assert len(new['screenshots'])==3
        for key,(base,restored) in titles.items():
            wrong=old['checks']['back_'+key]
            assert wrong==dict(shown=base,expected=restored,matched=False,restored=True)
            for action in ['back','forward','reload']:
                result=new['checks'][action+'_'+key]
                want=restored if result['restored'] else base
                assert result['matched'] and result['shown']==result['expected']==want
                if action=='back':assert result['restored']
            name=key+'-'+str(width)+'.png'
            data=(HERE/name).read_bytes()
            assert sha256(data).hexdigest()==new['screenshots'][name]
            assert unpack('>I',data[16:20])[0]==width
    races=receipt('Lifecycle.json')
    assert len(races)==4 and {(r['version'],r['width']) for r in races}=={(k,w) for k in [1,2] for w in [390,1366]}
    for r in races:
        older=r['version']==1
        js=(HERE/('v1/history.js' if older else 'history.js')).read_text(encoding='utf8').strip()
        assert sha256(js.encode('utf8')).hexdigest()==r['js_sha256']
        assert r['cached_holdings_page']==('Page 1 of 30' if older else 'Page 2 of 30')
        assert r['interrupted_month']==r['cached_month']==('Month 12' if older else 'Month 1')
        assert r['invalid_input']=='withheld' and r['partial_stop']=='11.76'
        assert r['matched_july_IL']==14 and r['matched_july_US']==538 and r['clamped_stock_page']==11
    return dict(baseline_mismatches=6,corrected_traversals=18,independent_checks=sum(expected.values()),
                rejected_mutations=review['rejected'],widths=len(now['widths']),csp=now['inline'])


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
