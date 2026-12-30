"""Read-only PIP-470 follow-up: original records, booked omission and causal clock."""
from pathlib import Path
from decimal import Decimal as D
from fractions import Fraction as Q
from hashlib import sha256
import json,runpy,sys,re

HOME=Path(__file__).resolve().parent
LOCK='faae33cc32f13ce33dac7c3c9537a3594b5f8edc7840278a1f1cf7f38df41ae0'

def check(label):
    return runpy.run_path(str(HOME/label))['verify']()

def key(x):
    return tuple(x[t] for t in ('window','signal','execution','micro'))

def proof():
    blob=(HOME/'Release.json').read_bytes()
    assert sha256(blob).hexdigest()==LOCK
    frozen=json.loads(blob)
    for name,h in frozen.items():
        p=HOME/name
        assert p.resolve()==p and p.is_relative_to(HOME)
        assert sha256(p.read_bytes()).hexdigest()==h,name
        if p.suffix=='.md':
            for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
                dest=(HOME/link).resolve()
                assert dest.is_relative_to(HOME.parents[2]) and dest.is_file(),link
    owners=json.loads((HOME/'Owners.json').read_bytes())
    assert {o['id'] for o in owners}=={'challenge','reference','critic'}
    assert len(owners)==len({o['file'] for o in owners})==len({o['task'] for o in owners})==3
    assert all(o['file'] in frozen for o in owners)

def verify():
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2]==(3,12)):
        raise RuntimeError('Use Python 3.12 -B -I -S')
    proof()
    replay=runpy.run_path(str(HOME/'rerun.py'))
    receipt,doc=replay['run']()
    assert receipt=='25b8049b44128b6e13d35a1dff8c647076ff8f2a44dc446b6670b793de7b7030'
    booked=check('reference/verify.py')
    opening=check('critic/verify.py')
    freed=check('reference/freed.py')
    resumed=check('critic/resume.py')
    assert opening['changed_caps']==opening['fresh_sales']==resumed['fresh_sales']==booked['fresh_sales']==0
    assert opening['full_paths']==opening['released_nominations']==8
    assert (resumed['verified_accounts'],resumed['required_hours'])==(8,52)
    assert resumed['caps_match'] and not resumed['cash_matches']
    rows={key(r):r for r in doc['accounts']}
    original={key(r):r for r in booked['accounts']}
    next_buy={key(r):r for r in freed}
    assert len(rows)==len(original)==16 and rows.keys()==original.keys()
    assert len(next_buy)==len(freed)==8
    full=[]
    for k,r in rows.items():
        prior=original[k]
        for i,j in [('old_cash','cash'),('event_net','event_net'),('booked','without_event')]:
            assert Q(r[i])==Q(prior[j])
        if k[0]=='restart':
            assert not prior['event_count'] and r['chronological']==r['old_cash']==r['booked']
            continue
        full.append(r)
        assert prior['event_count']==1 and not r['changed_caps'] and not r['below_threshold']
        assert r['old_sales']==r['new_sales'] and r['old_sizing_reviews']==r['new_sizing_reviews']
        assert r['matched_sizing']==r['new_sizing_reviews']-2
        assert r['changed_fields']=={'settled':r['common_later']} and r['common_change']==0
        assert len(r['later_added'])==2 and len(r['later_dropped'])==1
        changed=[(x['decision'],x['old'],x['new']) for x in r['status_changes']]
        assert changed==[('2025-10-09T00:00Z','busy','bought'),('2025-10-12T00:00Z','bought','busy'),
                         ('2025-10-12T18:00Z','busy','bought'),('2025-10-13T18:00Z','close','busy')]
        first,second=r['later_added']
        early=next_buy[k]
        tag=k[1][0].upper()+k[2][0].upper()+'/'+k[3]
        late=resumed['cases'][tag]
        assert early['next_busy'] and early['original_next_status']=='bought'
        assert early['next_decision']==r['later_dropped'][0]['decision']
        assert early['decision']==opening['paths']['full/'+tag]['released_nominations'][0][0]
        for col in ('decision','entry','exit','reason','symbol','hours'):
            assert first[col]==early[col],col
        for col in ('entry','exit','decision'):
            assert second[col]==resumed[col]
        for col in ('units','buy','debit','sell','credit','net','settled','cap'):
            assert first[col]==Q(early[col]) and second[col]==Q(late[col]),col
        assert first['settled']==Q(late['initial']) and second['gross']==Q(late['gross'])
        assert first['net']>0 and second['net']<0 and second['gross']>0
        assert Q(late['cash_difference'])==r['chronological']-r['old_cash']
        assert r['chronological_minus_booked']==first['net']+second['net']-r['later_dropped'][0]['net']
        assert not (r['missing'] or r['unresolved'] or r['outstanding_debit'])
    assert len(full)==8 and sum(x['common_later'] for x in full)==808
    assert sum(x['new_sizing_reviews'] for x in full)==opening['later_sizing_checks']==2188
    assert min(x['new_min_cash'] for x in full)==Q('8.619172462956')
    report=(HOME/'Review.md').read_text(encoding='utf-8')
    witness={(r['window'],r['micro']):r for r in booked['effects']}
    for r in doc['effects']:
        w,m=r['window'],r['micro']
        old,removed,actual=r['old_cash'],r['booked'],r['chronological']
        for basis,out in [('before',old),('after',removed)]:
            assert out=={k:Q(v) for k,v in witness[w,m][basis].items()}
        if w=='restart':
            assert old==removed==actual
            continue
        assert old['execution_average']>old['signal_average']
        assert actual['execution_average']<Q('.0089')<Q('.27')<actual['signal_average']
        for name in ('signal_k','signal_b','signal_average','interaction'):
            assert old[name]==removed[name]==actual[name]
        for signal,field in [('KuCoin','execution_k'),('Binance','execution_b')]:
            assert actual[field]-removed[field]==Q('0.000134336700')
            vals=[D(replay['exact'](v[field])) for v in (old,removed,actual)]
            assert vals[0]>vals[2]>vals[1]>0
            fields=[signal,'Base' if m=='0' else 'Extra',*(format(v,'.12f') for v in vals),
                    format(100*(1-vals[2]/vals[0]),'.4f')+'%']
            assert '| '+' | '.join(fields)+' |' in report
    return dict(verified=True,chronological_replays=8,restarts_unchanged=8,matched_later_sales=808,
                changed_common_caps=0,replacement_trades=16,gap_change='0.000134336700',
                execution_sign_changes=0,fresh_sales=0,decision='HOLD')

if __name__=='__main__':
    assert not sys.argv[1:]
    print(json.dumps(verify(),sort_keys=True))
