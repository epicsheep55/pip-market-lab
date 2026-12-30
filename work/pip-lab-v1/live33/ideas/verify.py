"""Read-only reproduction of PIP-464. Run Python 3.12 -B -I -S from the lab root."""
from contextlib import redirect_stdout
import csv
from decimal import Decimal as D
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
RUN = 'a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562'
EXTERNAL = '25e4f1f8bbd04bcdcb528f83896e6827d6711aeeff094ee59815e9cecf4b5e9f'
FEEDS = ('kucoin','binance')


def read(name):
    with (HERE/name).open(encoding='utf8',newline='') as f:
        return list(csv.DictReader(f))


def imported(name):
    return runpy.run_path(str(HERE/name))


def report_checks():
    report = (HERE/'Review.md').read_text(encoding='utf8')
    for name in ('Review.md','Handoffs.md','Freeze.md','event/Scope.md'):
        content = (HERE/name).read_text(encoding='utf8')
        for link in re.findall(r'\]\(([^)]+)\)',content):
            assert ((HERE/name).parent / link).exists(), (name,link)
    table = {}
    for row in read('Results.csv'):
        w,s,x,m = (row[k] for k in ('window','signal','execution','micro'))
        key = w,m,s,x
        assert key not in table
        table[key] = row
        assert D(row['cash'])==8+D(row['gross'])-D(row['cost'])
        assert int(row['reviews'])==sum(int(row[k]) for k in ('blank','busy','late','close','open','sales'))
        assert row['missing']==row['unresolved']=='0'
        if w=='full':
            assert row['top']=='ZEC' and ((D(row['no_asset'])>8)==(s==FEEDS[0]))
        else:
            assert w=='restart' and ((D(row['cash'])>8)==(s==FEEDS[0]))
    assert len(table)==16
    fees = {'0':'Base','200':'Extra'}
    for w in ('full','restart'):
        for m,fee in fees.items():
            cash = [f"{D(table[w,m,s,x]['cash']):.6f}" for s in FEEDS for x in FEEDS]
            assert '| ' + ' | '.join([w.title(),fee,*cash]) + ' |' in report
    booked = read('residual/event/Event.csv')
    proof = imported('event/review.py')['audit']()
    exposure = json.loads((HERE/'critic/event/Exposure.json').read_bytes())
    assert len(proof)==len(booked)==len(exposure['cases'])==4
    for a,b,c in zip(proof,booked,exposure['cases'],strict=True):
        assert (a['signal'],a['micro'])==(c['signal'],str(c['micro']))
        assert c['shared']==a['later_matched'] and c['later_reviews']==1660
        assert not c['only_k'] and not c['only_b'] and c['funded_between']==0
        assert not c['changed_status'] and not c['changed_occupancy'] and not c['different_plan']
        assert not c['different_cap'] and c['different_lot_sizes']==a['unit_differences']
        assert len(c['changed_exit'])==a['exit_differences']
        assert D(c['stressed_minimum'])==a['cap_margin']+D('6.20')
        assert [r[0] for r in c['release_interval']]==a['reviews']
        assert a['signal']==b['signal'] and a['micro']==b['micro']
        assert a['gap']==D(b['before']) and a['event']==D(b['delta'])
        assert a['rest']==D(b['remaining'])>0 and b['positive']=='1' and b['restart_count']=='0'
        assert abs(a['percent']/100-D(b['share']))<=D('0.0000000000005')
        assert len(a['reviews'])==4 and not a['nominees'] and not a['purchases']
        assert not a['status_changes'] and not a['later_unmatched'] and not a['cap_differences']
        assert a['later_matched']==(106 if b['signal']=='kucoin' else 98)
        assert a['cap_margin']>D('1.65')
        signal = 'KuCoin' if a['signal']=='kucoin' else 'Binance'
        line = f"| {signal} | {fees[b['micro']]} | {a['gap']:.6f} | {a['event']:.6f} | {a['percent']:.2f}% | {a['rest']:.6f} |"
        assert line in report
    return proof


def reproduce():
    cross = imported('cross.py')
    run,files,counts = cross['confirm']()
    assert run==RUN and counts==dict(original=1088,cross_new=372,cross_repeated=144)
    other = LAB / 'live33/challenge/Agreement.json'
    assert sha256(other.read_bytes()).hexdigest()==EXTERNAL
    agreement = json.loads(other.read_bytes())
    for name in ('Results.csv','Sales.csv','Reviews.csv'):
        assert agreement['inputs']['live33/ideas/'+name] == files[name]
    assert agreement['crossed']==dict(accounts=8,sales=564,reviews=9744,stops=20)
    assert agreement['complete'] and agreement['matched']==16 and not agreement['fresh_sales']
    for owner in ('residual/novelty.py','residual/inventory.py','residual/crossreuse.py',
                  'residual/hours.py','critic/verify.py','critic/labels.py','critic/decisions.py',
                  'residual/event/guard.py','residual/event/verify.py',
                  'critic/event/verify.py','critic/event/synthetic.py'):
        with redirect_stdout(io.StringIO()):
            runpy.run_path(str(HERE/owner), run_name='__main__')
    proof = report_checks()
    return proof


def owner_checks():
    roster = json.loads((HERE/'Owners.json').read_bytes())
    assert len(roster)==3 and len({r['task'] for r in roster})==3
    assert {r['id']:r['file'] for r in roster}=={
        'ideas':'Results.csv','residual':'residual/CrossReuse.json','critic':'critic/Decisions.json'}
    assert all((HERE/r['file']).is_file() for r in roster)


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S live33/ideas/verify.py')
    release = json.loads((HERE/'Release.json').read_bytes())
    assert release['study']=='PIP-464' and release['challenge']==EXTERNAL and release['run']==RUN
    for name,pin in release['files'].items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    owner_checks()
    proof = reproduce()
    print('PIP-464 verified 16 cases, 8 original and 8 crossed. No missing records or fresh sales.')
    print('Four execution gaps after removing the specified booked event:',*(str(a['rest']) for a in proof))


if __name__ == '__main__':
    verify()
