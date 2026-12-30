"""Compare only aggregate calculations and hypothetical amounts after the seal."""
import hashlib,json,sys
from decimal import Decimal as D
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from clock import put


def read(path):
    return json.loads(path.read_bytes())


def units(usd):
    value=D(usd)*10**6
    assert value==int(value)
    return int(value)


def compare(period):
    base=HERE.parent
    doc=read(base/(period+'.json'))
    seal=base/'Seal.json'
    assert doc['seal']==hashlib.sha256(seal.read_bytes()).hexdigest()
    assert all(hashlib.sha256((base/k).read_bytes()).hexdigest()==v
               for k,v in read(seal)['manifest']['files'].items())
    due=read(HERE/'Funding.json')[period]
    gate=doc['admission']
    for lhs,rhs in [('minimum_required','required_floor_usd'),
                    ('profile_required','required_old_floor_usd'),
                    ('ticket_required','required_ticket_usd'),
                    ('minimum_immediate_receipt','reverse_each_fee_rounded_usd')]:
        assert gate[lhs]==units(due[rhs])
    assert not gate['minimum_fits'] and not gate['ticket_fits']
    assert {k for k,v in gate['stop_possible'].items() if v}=={'reuse'}
    assert doc['admitted']==0 and doc['unchanged_cash']==units('8')
    meta=doc['context']
    quality=meta['quality']
    usable=quality.get('usable',0)
    missing=quality.get('absent',0)+quality.get('not_selected',0)
    available=meta['checks_with_in_period_predecessor']
    assert sum(quality.values())==48 and available==48-missing
    counts=dict(scheduled=48,with_predecessor=available,missing=missing,
                usable=usable,present_but_blocked=available-usable)
    count=0
    for task in doc['dated']:
        dated=due['October' if task['rate']==5080 else 'December']
        wrapped=False
        n=0
        for row in task['attempts']:
            if row['entry']=='not_selected':
                assert not row['bought']
                continue
            assert row['bridge_needed']==(not wrapped)
            assert row['bridge_if_new']==units(dated['bridge_deposit_usd'])
            solo=[units(dated['target_only_'+kind+'_usd']) for kind in ('small','extended')]
            assert row['target_only_reserve'] in solo
            reserve=row['target_only_reserve']+(0 if wrapped else units(dated['bridge_deposit_usd']))
            assert row['reserve']==reserve and row['estimate_fits']==(reserve<=units('.80'))
            assert row['bought']==(row['entry']=='priced' and row['estimate_fits'])
            wrapped=wrapped or row['bought']
            n+=int(row['bought'])
            count+=1
        assert task['bought']==n and task['provisional_admitted']==0
        if task['rate']==5080:
            assert not n
    counts['independent_reserve_checks']=count
    exact=units(due['reverse_minimum_usd'])
    rounded=units(due['public_minimum_usd'])
    both=units(due['reverse_each_fee_rounded_usd'])
    changes=priced=0
    for item in doc['immediate']:
        assert item['minimum']==both and item['rounded_screen']==rounded
        for field in ('unchanged','post_buy'):
            x=item[field]
            if x['state']!='priced':
                continue
            priced+=1
            assert x['meets_floor']==(x['receipt']>=both)
            assert x['meets_rounded']==(x['receipt']>=rounded)
            changes+=int((x['receipt']>=exact)!=x['meets_floor'])
    counts.update(immediate_comparisons=priced, altered_by_rounding=changes)
    assert changes==0
    selected=next(c for c in doc['conditional'] if c['setup']=='reuse' and c['haircut_bps']==75)
    strict=next(c for c in selected['cases'] if c['cover']=='strict')['separate']
    ledger=strict['ledger']
    assert ledger['same_three_passive']==3*units(due['fee_free_passive_change_usd'])
    counts['strict_standard_reuse_sales']=ledger['closed']
    counts['strict_standard_reuse_positive']=ledger['wins']
    counts['strict_standard_reuse_unresolved']=ledger['unresolved']
    counts['strict_standard_reuse_declined']=ledger['declined']
    assert ledger['closed']+ledger['unresolved']+ledger['declined']==3
    return counts


if __name__=='__main__':
    put('Compared.json',{k:compare(k) for k in ('opening','late')})
    print('Aggregate clocks, dated costs and immediate receipt thresholds agree.')
