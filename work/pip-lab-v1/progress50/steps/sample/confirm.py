"""Bind an anonymous market-screen result to a second reading. No wallet, HTTP or app access."""
from pathlib import Path
import sys,hashlib,json,runpy,math
from datetime import datetime, UTC
F=Path(__file__).resolve().parent
S=F.parents[1]/'execution/round24'
def raw(p):
    assert p.resolve()==p and p.is_file() and p.stat().st_size<2000000
    return p.read_bytes()
def h(p):return hashlib.sha256(raw(p)).hexdigest()
def keys(pairs):
    result=dict(pairs)
    assert len(pairs)==len(result)
    return result
def obj(p):return json.loads(raw(p),object_pairs_hook=keys)
def result():
    assert not (F/'Unavailable.json').exists()
    a=obj(F/'Attempt.json')
    b=obj(F/'Findings.json')
    rows=obj(F/'Rows.json')
    other=obj(S/'Result.json')
    assert a['time']>=1798583370 and a['time']<1798583940
    assert a['program']==h(F/'first.py')
    assert a['plan']==h(F/'Plan.md')=='6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135'
    assert b['attempt']==h(F/'Attempt.json')
    assert b['disarmed_before']and b['disarmed_after']and b['no_rotation_during_read']and b['reference_only']
    assert b['raw_validated']==len(rows)==b['observations']==other['count']>0 and b['unreadable']==0
    assert b['rows']==other['rows_sha256']==h(F/'Rows.json')
    assert b['eligible_at_review']==other['mature']and b['rejected']==other['rejected']
    assert b['qualifying']==other['qualifying']and b['exact50']==other['exact50']
    assert other['coverage']['ok']is True and other['approval_granted']is False
    assert b['fresh_trades']==other['forward_trades']==0
    assert b['costs_verified']is b['route_verified']is False
    assert b['selected']==other['first']==(b['qualifying']or [None])[0]
    assert b['selected_exact50']==bool(other['chosen_exact50'])
    assert runpy.run_path(str(S/'check.py'))['read_projection']()==other
    assert len(raw(S/'Review.md'))>200
    chosen=b['selected']
    if chosen is not None:
        r=rows[chosen]
        assert r['i']==chosen and r['asset']!=r['pool']and 0<=r['at']-r['migration_at']<=90
        assert all(r[k]is True for k in ('covered','confirmed','source','same_mint','same_pool','dex','migration','rug','macro'))
        assert not r['veto']
    return dict(confirmed=chosen is not None,selected=chosen,rows=b['rows'],findings=h(F/'Findings.json'),
                independent=h(S/'Result.json'),proof=h(S/'Review.md'),live_authority=False,trades=0)
def main():
    assert sys.flags.isolated and sys.flags.no_site and __debug__ and sys.version_info[:2]==(3,12)
    assert sys.argv[1:] in (['confirm'],['verify'])
    x=result()
    dest=F/'Confirmation.json'
    rec=(json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
    assert dest.resolve()==dest
    if sys.argv[1]=='confirm':
        with dest.open('xb')as w:w.write(rec)
    assert raw(dest)==rec
    print('at review',x['confirmed'],'first index',x['selected'],'new trades',x['trades'],'receipt',h(dest))
if __name__=='__main__':main()
