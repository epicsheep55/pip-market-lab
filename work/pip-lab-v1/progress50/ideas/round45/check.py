"""Read-only verification of PIP-383. No scoring or quote retrieval."""
from hashlib import file_digest
from pathlib import Path
import json
import re
import subprocess
import sys

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and
        sys.flags.isolated and sys.flags.no_site and len(sys.argv)==1):
    raise SystemExit('Use Python 3.12 -B -I -S check.py')
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
OWNERS=['steady','breadth','recovery','expansion','residual','retest','downside','dip','critic','ideas']


def digest(path):
    assert path.resolve()==path and path.is_file() and path.is_relative_to(LAB)
    with path.open('rb') as f:
        return file_digest(f,'sha256').hexdigest()


def inputs():
    documents={}
    pins={}
    for n,owner in enumerate(OWNERS,1):
        folder=HERE/owner if n<10 else HERE
        script=folder/('coverage.py' if n in (3,5) else 'inventory.py' if n==10 else 'check.py')
        recorded=(folder/f'{n:02}.json').read_bytes()
        doc=json.loads(recorded)
        sources=doc['inputs'] if n!=8 else doc['input_sha256_relative_to_lab']
        for name,value in sources.items():
            pin=value['sha256'] if n==7 else value
            assert pins.setdefault(name,pin)==pin,name
        documents[n]=(script,recorded,doc)
    assert len(pins)==67
    for name,pin in pins.items():
        assert digest(LAB/name)==pin,name
    return documents,pins


def crosscheck(j):
    a,b,c,d,e,f,g,h,i,k=[j[n][2] for n in range(1,11)]
    assert a['USDT']['complete_three_hours']==24120
    assert a['USDC']['calendar_hours']==i['solana_activity']['calendar_hours']==17520
    prior=k['prior_USDC_mask']
    alias=i['solana_activity']
    for m,n in [('absent_by_pair','missing_by_symbol'),('missing_pair_hours','missing_symbol_hours'),
                ('missing_clock_hours','hours_missing_at_least_one'),('shared_activity_hours','hours_all_active'),
                ('longest_complete_hours','longest_active_hours'),('first_ready','earliest_six_hour_review')]:
        assert prior[m]==alias[n]
    assert alias['longest_start_until_exclusive']==[prior['longest_from'],prior['longest_end_exclusive']]
    assert prior['longest_complete_hours']==2781<h['fresh_100']['hours_per_name']
    assert prior['missing_clock_hours']==418 and prior['missing_pair_hours']==550
    assert not c['fresh2']['reviews_with_all_seven'] and not c['extension_history']['unseen_cohorts']
    for name in ('fresh2','legacy'):
        panel=c[name]
        assert not panel['unseen'] and not panel['full_roster_continuous']
        assert panel['valid_asset_hours']+panel['missing_asset_hours']==7*panel['hours_per_ticker']
    assert c['legacy']['reviews_with_all_seven']==5416
    assert d['already_used'] and d['daily_rows']==31044 and not d['comparison']['hourly_rows_supplied']
    assert b['sectors']['previously_studied'] and b['breadth_premium']['all_26_hourly_review'] is None
    cat=k['catalogue_check']
    assert set(cat['original'])==set(e['paired_symbols']) and e['outside_baseline']==[]
    for label in ('upper','next'):
        row=b['sectors']['groups'][label]
        archived=cat['prior_sector_groups'][label]
        assert sorted(s+'USDT' for s in row['absent_from_kucoin'])==archived['absent_from_second_feed']
        assert sorted(s+'USDT' for s in row['symbols'])==sorted(f['groups'][label]['pairs'])
        assert not row['independent_two_feed_complete']
        assert not f['groups'][label]['complete_sizing_and_exit_evidence']
    upper=b['sectors']['groups']['upper']['complete_seven']
    second=b['sectors']['groups']['next']['complete_seven']
    assert upper['consecutive_hours']==25560 and second['consecutive_hours']==785
    assert second['reviews_with_25h_exit']==99
    assert cat['extra_rows_to_corroborate_prior_upper_only']==2*e['shared']['hours_per_pair']==23712
    assert i['sector_inventory_outside_main']['previously_named']==cat['complete_outside_baseline']==7
    assert not i['sector_inventory_outside_main']['with_quantity_rule']
    assert sum(i['repeated_zip_digests']['later_against_sectors'].values())==e['binance']['reused']==20
    assert f['supported_nonbaseline_groups']==[] and not g['historical_exact_size_execution_established_by_reviewed_material']
    assert all(h['checks'].values()) and h['ordinary_sale_spacing_hours']==30
    assert h['fresh_100']['required_rows_two_feeds']==(168+99*30+26)*7*2==44296
    assert h['full_487_days']['required_rows_two_feeds']==cat['fresh_seven_rows_both_sources']==165984
    assert h['full_487_days']['reviews']==e['full']['reviews']==1948
    assert h['overlap_122_days']['reviews']==e['restart']['reviews']==488
    assert all(k[field]==0 for field in ('new_observations','new_eligible_cohorts','new_protocols','scores'))


def manifest():
    documents,pins=inputs()
    crosscheck(documents)
    files={}
    for p in sorted(HERE.rglob('*')):
        if not p.is_file() or p==HERE/'Release.json':
            continue
        files[p.relative_to(HERE).as_posix()]=digest(p)
        if p.suffix=='.md':
            for href in re.findall(r'\]\(([^)]+)\)',p.read_text('utf-8')):
                target=(p.parent/href.split('#')[0]).resolve()
                assert target.is_relative_to(LAB) and target.is_file(),(p.name,href)
    assert len(OWNERS)==len(set(OWNERS))==10
    assert all(f'| {owner} |' in (HERE/'Owners.md').read_text('utf-8') for owner in OWNERS)
    return dict(task='PIP-383',owners=OWNERS,inputs=pins,files=files,eligible_new_cohorts=0,
                original_market_observations=0,simulations=0,closed='No qualifying unused alternative')


def verify():
    receipt=json.loads((HERE/'Release.json').read_bytes())
    assert receipt==manifest()
    for n,(script,expected,doc) in inputs()[0].items():
        output=subprocess.run([sys.executable,'-B','-I','-S',str(script)],capture_output=True,
                              timeout=45,check=True,cwd=script.parent)
        assert not output.stderr
        assert json.loads(output.stdout)==doc
        assert output.stdout.replace(b'\r\n',b'\n')==expected.replace(b'\r\n',b'\n'),script
    assert receipt==manifest()
    print('PIP-383 verified 10 numbered records, 67 distinct pinned inputs and 10 contributors')
    print('No qualifying unused cohort, new price, protocol or score')
    print('Release.json',digest(HERE/'Release.json'))


if __name__=='__main__':
    verify()
