"""PIP-423. Fictional arithmetic only. Verify files without writing or accepting evidence."""
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json, sys

HERE = Path(__file__).resolve().parent
P = HERE.parents[1]
EX = P/'execution/round57'
COST = HERE.parent/'round57'
OWNERS = dict(impulse='translate',distance='challenge',separation='funding',efficiency='loss',
              range_room='opening',breadth='cash',churn='recovery',reversal='counts',critic='audit')
PINS = {'Results.json':'75d6a21338d002d22a855e9f832d5b6929b59c2883a9b7214d11c2984c0568dd',
        'adapter.py':'b3b7a65f55a0419829fcdcab73f38f8fc5d854da06fc922939f4469500a0ef83',
        'recheck.py':'d3b56f7b77f3e9eb663cb576c62b755af1a4f40a9b48a01028b9e9c297e28f13'}
RELEASE = '5818828ee48ddd6143b86738669e29b17e9b931c2df26ef175f0da4fdfb0170e'


def sha(blob):
    return sha256(blob).hexdigest()


def exact(x):
    if type(x) is not F:
        raise TypeError('Unknown quantity')
    with localcontext(prec=100):
        text = format(Decimal(x.numerator)/Decimal(x.denominator),'f')
    assert F(text)==x
    return text


def pack(obj):
    return (json.dumps(obj,default=exact,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')


def checked(path,pin):
    raw = path.read_bytes()
    assert path.resolve()==path and sha(raw)==pin
    return raw


def manifest():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and len(sys.argv)==1 and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S without arguments')
    for name,pin in PINS.items():
        checked(EX/name,pin)
    release = json.loads(checked(COST/'Release.json',RELEASE))
    source = json.loads(checked(COST/'Frozen.json',release['frozen']))['method']
    names = ('calculator.py separation/setup.py range_room/limits.py efficiency/return_floor.py '
             'breadth/cash.py churn/offered.py reversal/disproof.py').split()
    for name in names:
        checked(COST/name,source[name])
    for name in ('Display.json','Results.json'):
        checked(COST/name,release['files'][name])
    method = ['Plan.md','verify.py']+[f'{k}/{v}.py' for k,v in OWNERS.items()]
    return pack(dict(task='PIP-423',execution=PINS,cost_release=RELEASE,
                     method={n:sha((HERE/n).read_bytes()) for n in method}))


def preflight():
    mods = {k:run_path(str(HERE/k/(v+'.py'))) for k,v in OWNERS.items()}
    tests = {k:m['tests'](mods['impulse']['validate']) if k=='distance' else m['tests']()
             for k,m in mods.items()}
    assert all(type(n) is int and n>0 for n in tests.values())
    return mods,tests


def census(mods):
    prior = json.loads(checked(EX/'Results.json',PINS['Results.json']))
    assert prior['task']=='PIP-415' and prior['trusted'] is prior['live_authority'] is False
    assert all(prior[k]==0 for k in ('verified_trades','official_credit','calls_added',
                                     'delays_added_ms','second_receipts_issued','new_price_observations'))
    records = mods['impulse']['load'](EX)
    history = prior['closed_synthetic_batches']
    assert len(records)==history['compatible_bodies']==history['checker_unavailable']==13
    assert history['admissible']==0 and history['withheld_pairs']==2 and history['unbound_slots']==9
    assert set(history['same_gaps_per_pair'].values())=={13}
    assert all(set(r)=={'principal','units','back'} and all(type(n) is int for n in r.values())
               and r['principal']==500_000 and r['units']==992_600 for r in records)
    groups = Counter((r['principal'],r['units'],r['back']) for r in records)
    assert {str(k[2]):n for k,n in groups.items()}==history['minimum_back_micro_usdc']
    return groups,history['same_gaps_per_pair']


def evaluate(mods,calc,lot,copies,case,sol,usdc,rents):
    principal,units,back = lot
    size,bridge,rent = (case[k] for k in ('size','bridge','rent'))
    c = dict(principal=principal, units=units, back=back, entry=50_000, exit=50_000,
             size=size,bridge=bridge,rent=rent,cap=620_000,floor=420_000,sol=sol,usdc=usdc)
    row = {k:v for k,v in c.items() if k not in ('sol','usdc','floor','cap')}
    row['copies'] = copies
    for name in ('efficiency','range_room','breadth','churn'):
        part = mods[name]['evaluate'](c)
        assert not part.keys() & row.keys()
        row.update(part)
    # Use the original arithmetic as a control, without carrying over observations.
    ref = calc(principal,size,bridge,50_000,50_000,sol,usdc,rents,extra=0,back=back)
    assert ref['live_authority'] is False and ref['hypothetical'] is True
    assert all(ref[k]==v for k,v in case.items()) and row['need95']==ref['need95']
    assert ref['passes']==(row['fits'] and row['passes95'] and row['opening'])
    assert row['immediate']+rent*sol/1000==row['released']
    assert -row['loss_pct']*principal*max(usdc,1)/100==row['released']
    for k,v in (('recover_locked','immediate'),('recover_released','released')):
        row[k] = case[k]
        assert (back>=case[k])==(row[v]>=0)
    def cash(t,fee):
        return mods['breadth']['balance'](c,t,fee)
    recovered,limit,gain = (row[k] for k in ('min_return','close_max','close_gain_max'))
    if recovered is None:
        assert limit is gain is None and cash(rent,0)<0
    else:
        assert 0<=recovered<=rent and cash(recovered,0)>=0
        assert not recovered or cash(recovered-1,0)<0
        assert cash(rent,limit)>=0>cash(rent,limit+1)
        assert (gain is None and cash(rent,0)==0) or (cash(rent,gain)>0>=cash(rent,gain+1))
    return row


def build():
    frozen = manifest()
    assert (HERE/'Frozen.json').read_bytes()==frozen
    mods,tests = preflight()
    groups,gaps = census(mods)
    sol,usdc,rents,conditions = mods['separation']['load'](COST)
    calc = run_path(str(COST/'calculator.py'))['calculate']
    rows = [evaluate(mods,calc,lot,n,case,sol,usdc,rents)
            for lot,n in sorted(groups.items()) for case in conditions]
    assert len(rows)==12
    raw = pack(rows)
    counts = mods['reversal']['summarize'](rows)
    independent = mods['critic']['check'](P,rows)
    assert raw==pack(rows) and manifest()==frozen
    assert counts['pairs']==13 and counts['weighted_comparisons']==78
    results = dict(task='PIP-423',fictional=True,admissible=False,live_authority=False,
                   verified_trades=0,official_credit=0,new_observations=0,independent_receipts=0,
                   calls=0,actual_closure_fee=None,actual_deposit_return=None,source_gaps=gaps,
                   first_missing='Independent binding of both legs to one identified market and absolute review time',
                   units=dict(principal='micro-USDC',units='raw buy minimum and sale input',back='micro-USDC minimum',
                              entry_exit_rent_and_closure_limits='lamports',loss_pct='signed percent before rent',
                              token_loss_pct='signed percent in raw USDC',margin='microdollars over strict opening stop',
                              immediate_released='net microdollars with no release or full later release and zero added expense',
                              copies='retained synthetic bodies, no independent observations'),
                   sol_usd=sol,usdc_usd=usdc,counts=counts,rows=rows)
    output = pack(results)
    meta = dict(task='PIP-423',frozen=sha(frozen),owners=['costs',*OWNERS],tests=tests,
                independent=independent,results=sha(output),admissible=False,
                independent_observations=0,live_authority=False)
    return output,meta


def release(meta):
    return pack(dict(**meta,review=sha((HERE/'Review.md').read_bytes())))


if __name__=='__main__':
    raw,meta = build()
    assert (HERE/'Results.json').read_bytes()==raw
    seal = release(meta)
    assert (HERE/'Release.json').read_bytes()==seal
    print('PIP-423 verified 13 synthetic pairs, 6 conditional setups, no observations,',
          sum(meta['tests'].values()),'synthetic checks')
    print('Release SHA-256',sha(seal))
