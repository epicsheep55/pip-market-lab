"""PIP-622. Offline release rehearsal. Zero configured public or account clients."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from hashlib import sha256
import subprocess,json,sys,re
from datetime import datetime,timezone

HOME=Path(__file__).resolve().parent
GROUPS=["earlier threshold sale_impact large","positive empty payment wrong_pool partial","safety access wrong sale_bps missing backoff","floor flat under sale_missing scope","impact stale excess reverse off_band rank"]
FILES=["Plan.md","Sources.json","scanner.py","dispatcher.py","receipt.py","controls.py","../../market/fifty/independent.py","../../signal/fifty/independent.py","../../routes/fifty/independent.py","../../../live33/fixed/operator/trial03.json"]+['Controls.md','rehearse.py','once.py']
FIXED=HOME.parents[2]/'live33/fixed'
def digest(p):return sha256(p.read_bytes()).hexdigest()
def serialize(d):return (json.dumps(d,ensure_ascii=True,indent=1,sort_keys=True)+'\n').encode('ascii')
def sources():
    meta={name:digest(HOME/name) for name in FILES}
    assert (HOME/'Sources.json').is_file()
    src=json.loads((HOME/'Sources.json').read_bytes())
    assert src['route']==meta['dispatcher.py']
    assert meta['../../../live33/fixed/operator/trial03.json']=='0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6'
    return meta

def test(group):
    r=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(HOME/'controls.py'),*group.split()],
        stdin=subprocess.DEVNULL,cwd=HOME,capture_output=True,timeout=145)
    if r.returncode:
        print(group,r.stderr[-490:].decode(errors='replace'))
        return []
    return [json.loads(line) for line in r.stdout.splitlines()]

def validate(results):
    rows={r['case']:r for r in results}
    assert len(rows)==len(results)==26 and sorted(rows)==sorted(' '.join(GROUPS).split())
    paired={'positive','earlier','threshold','under','floor','flat'}
    passing={'positive','earlier','threshold'}
    no_calls={'empty','rank','safety','large','sale_missing'}
    stops={'access','payment','backoff','wrong','scope','wrong_pool','reverse'}
    sale=paired|{'partial','sale_impact','reverse','sale_bps'}
    for k,r in rows.items():
        assert r['orders']==r['credit']==0 and r['paired']==int(k in paired)
        assert r['match']==int(k in passing)
        assert r['selected']==(1 if k=='earlier' else 0 if k in passing else None)
        assert r['entry']==int(k not in no_calls) and r['sale']==int(k in sale)
        assert r['hold']==({'rank':'unknown_original_rank','empty':'empty','partial':'partial_sources'}.get(k)
                          or ('guard_closed' if k in stops else None)),k
        assert r['independent']==(r['hold'] is None)
        assert r['roles']==(36 if k=='earlier' else 12 if r['independent'] or k=='partial' else 0),k
        if k in passing:assert max(r['votes'])==4
    assert rows['partial']['net_micro']==rows['positive']['net_micro']==['476152.00']
    assert rows['earlier']['net_micro']==[None,'476152.00',None]
    assert rows['threshold']['net_micro']==['475000.00']
    assert rows['floor']['net_micro']==rows['under']['net_micro']==['474999.00']
    assert rows['flat']['net_micro']==['452628.00']
    assert rows['large']['amount']==750000
    assert rows['wrong_pool']['guard']['route_binding']==rows['scope']['guard']['response_scope']==1
    for k,label in [('stale','entry_stale_or_invalid'),('off_band','price_band'),('impact','entry_impact'),
                    ('missing','entry_impact_unknown'),('excess','entry_slippage'),('sale_bps','exit_slippage'),
                    ('sale_impact','exit_impact')]:
        assert rows[k]['reason']==label,k
    return True

def run(tag):
    assert re.fullmatch('run[0-9]{2}',tag) and not (HOME/'one').exists()
    dest=HOME/tag
    dest.mkdir(exist_ok=False)
    pre=sources()
    with (dest/'Start.json').open('xb') as f:
        f.write(serialize(dict(code=pre,groups=GROUPS,started=datetime.now(timezone.utc).isoformat())))
    with ThreadPoolExecutor(max_workers=4) as workers:
        data=[row for section in workers.map(test,GROUPS) for row in section]
    with (dest/'Tests.json').open('xb') as f:f.write(serialize(data))
    assert pre==sources() and validate(data)
    proof=dict(code=pre,setup=digest(dest/'Start.json'),outcomes=digest(dest/'Tests.json'),tests=len(data),
             closed=datetime.now(timezone.utc).isoformat(),synthetic=True,market_credit=0,orders=0,network=0)
    with (dest/'Pass.json').open('xb') as f:f.write(serialize(proof))
    print(tag,len(data),digest(dest/'Pass.json'))
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
    run(sys.argv[1])
