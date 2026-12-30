"""Read-only private trial verification. No market or collector calls."""
from decimal import Decimal as D
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys

ROOT=Path(__file__).resolve().parent


def local_only(event,args):
    if event.startswith(('socket.', 'subprocess.', 'urllib.', 'http.client.', 'os.spawn',
                         'os.exec', 'os.system', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir')):
        raise PermissionError(event)
    if event=='open' and args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND):
        raise PermissionError('writes disabled')


def load(file):
    return runpy.run_path(str(ROOT/file))


def read(name):
    return json.loads((ROOT/name).read_bytes())


def digest(name):
    return sha256((ROOT/name).read_bytes()).hexdigest()


def validate_accounts(actual,independent,before,limits):
    by_id={(row['capital'],row['fee_bps'],row['market']):row for row in independent['predictions']}
    margins={(row['capital'],row['fee_bps'],row['market']):row for row in limits['thresholds']}
    assert len(by_id)==len(margins)==12
    assert actual['research_only'] is True and actual['orders']==0 and actual['live_authority'] is False
    assert [actual[k] for k in ('first_usable','later_usable','matched_markets')]==[
            independent[k] for k in ('covered_first','covered_second','matched')]
    assert len(actual['cases'])==4
    tested=set()
    for case,initial in zip(actual['cases'],before['cases']):
        cap=int(D(case['capital_usd']))
        rate=case['fee_bps_each_side']
        assert case['paper_entries']==initial['paper_entries']
        assert case['entry_debit_usd']==initial['entry_debit_usd']
        paid=earned=marked=Fraction(0)
        unpriced=entries=sales=0
        for line,earlier in zip(case['positions'],initial['positions']):
            key=cap,rate,line['market']
            assert key not in tested
            tested.add(key)
            ref=by_id[key]
            ex_ante=margins[key]
            assert line['status']==ref['status']
            assert line['entry_cost']==ex_ante['debit']
            for fn in ('entry_cost','entry_fee','entry_gross','quantity'):
                assert line[fn]==earlier[fn]
            for fn in ('quantity','residual','entry_gross','entry_fee','entry_cost',
                       'exit_gross','exit_fee','exit_proceeds','pnl'):
                if ref[fn] is None:
                    assert line[fn] is None
                else:
                    assert type(line[fn]) is str and Fraction(line[fn])==Fraction(ref[fn]), (key,fn)
            if line['status']=='no_entry':
                assert Fraction(ref['cash'])==cap
                continue
            assert Fraction(ex_ante['depth_required'])==Fraction(line['quantity'])
            entries+=1
            paid+=Fraction(ref['entry_cost'])
            if line['status']=='open':
                assert line['exit_proceeds'] is None and line['pnl'] is None
                assert Fraction(line['residual'])==Fraction(line['quantity'])
                unpriced+=1
            else:
                sales+=1
                earned+=Fraction(ref['exit_proceeds'])
                marked+=Fraction(ref['pnl'])
                observation=next(o for o in actual['observations'] if o['market']==key[2])
                assert Fraction(observation['later_bid_size'])>=Fraction(ex_ante['depth_required'])
                assert (Fraction(ref['pnl'])>=0)==(Fraction(observation['later_bid'])>=Fraction(ex_ante['minimum_bid']))
        assert 0<=paid<=cap
        assert Fraction(case['cash_before_sales_usd'])==cap-paid
        assert Fraction(case['remaining_cash_usd'])==cap-paid+earned
        assert Fraction(case['exit_credit_usd'])==earned
        assert case['paper_entries']==entries and case['paper_sales']==sales
        assert case['unpriced_positions']==unpriced and case['no_entries']==3-entries
        if sales:
            assert Fraction(case['closed_only_pnl_usd'])==marked
        else:
            assert case['closed_only_pnl_usd'] is None
        if unpriced:
            assert case['portfolio_pnl_usd'] is case['ending_value_usd'] is None
        else:
            assert Fraction(case['portfolio_pnl_usd'])==earned-paid
            assert Fraction(case['ending_value_usd'])==cap+earned-paid
    assert tested==set(by_id)


def verify(pre=False):
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise RuntimeError('Run Python 3.12 with assertions enabled')
    freeze=read('Freeze.json')
    assert all(digest(name)==d for name,d in freeze['files'].items())
    owners=read('Owners.json')
    assert len(owners)==3 and {o['id'] for o in owners}=={'execution','stop_gap','critic'}
    assert len({o['file'] for o in owners})==3 and all(o['file'] in freeze['files'] for o in owners)
    first=read('FirstBook.json')
    failed=read('First.json')
    assert failed['books']==[] and failed['issue']=='market_match'
    assert failed['rules_receipt']['sha256']==first['rules_receipt']['sha256']
    assert failed['finished_ns']<first['started_ns']<first['finished_ns']<freeze['frozen_ns']
    model=load('simulate.py')
    before=read('BeforeExit.json')
    assert model['run'](first,None)==before
    limits=load('stop_gap/margins.py')['check']()
    assert limits==read('stop_gap/Thresholds.json') and digest('stop_gap/Thresholds.json')==model['LIMITS']
    sizing=load('stop_gap/test.py')['check']()
    critic=load('critic/check.py')['check']()
    synthetic=load('controls.py')['check']()
    assert len(synthetic['incomplete'])==24 and synthetic['exact_gap_checks']==8
    assert sizing['synthetic_cases']==51 and critic['synthetic_cases']==144
    assert critic['original_identity_conflict_ignored'] and critic['revised_identity_conflict_rejected']
    if pre:
        assert not (ROOT/'SecondBook.json').exists()
        actual=before
    else:
        end=read('End.json')
        assert end['freeze_sha256']==digest('Freeze.json') and end['orders']==0
        if end['second_sha256']:
            assert end['second_sha256']==digest('SecondBook.json')
            second=read('SecondBook.json')
            assert freeze['frozen_ns']<second['started_ns']<second['finished_ns']<=end['closed_ns']
        else:
            assert not (ROOT/'SecondBook.json').exists()
        actual=model['simulate']()
        assert actual==read('Result.json')
        assert (json.dumps(actual,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode()==(
            ROOT/'Result.json').read_bytes()
    validate_accounts(actual,critic,before,limits)
    return dict(first=actual['first_usable'],later=actual['later_usable'],matched=actual['matched_markets'],
                independent_economic_comparisons=len(critic['predictions']),synthetic_sizing=sizing['synthetic_cases'],
                synthetic_critic=critic['synthetic_cases'],synthetic_incomplete=len(synthetic['incomplete']),
                exact_gap_checks=synthetic['exact_gap_checks'],verified=True,orders=0,research_only=True)


if __name__=='__main__':
    sys.dont_write_bytecode=True
    sys.addaudithook(local_only)
    if sys.argv[1:] not in ([],['--preflight']):
        raise SystemExit('Only optional --preflight')
    print(json.dumps(verify(bool(sys.argv[1:])),sort_keys=True))
