"""Second-pass challenge. Coupled pages, valid identities in two roles, and digest checks."""
from pathlib import Path
import sys,copy
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import fixtures as f,receipt,pages
from receipt import demand,digest,encode
from compare import verify_result,blocked
from counterexamples import example
from unittest.mock import patch
sys.path.insert(0,str(HERE.parent))
from screen import screen

def collisions():
    cases=0
    all_facts=list(f.bulk(2000))
    original=[i.materialise()for i in all_facts]
    for a,b in [(0,1000),(1730,11),(997,1999),(1996,0)]:
        rows=copy.deepcopy(original)
        mint=all_facts[a].clean()['mint']
        rows[b]['id']=mint
        expected=f.expected(rows,[r for r in all_facts if r.i not in (a,b)])
        result=screen(rows,pages.BASE)
        demand(verify_result(result,expected) and result['excluded']=={'alias':2})
        cases+=1
        # Both individually valid on separate pages.
        for group in [rows[:1000],rows[1000:]]:
            demand(screen(group,pages.BASE)['eligible_pools']==1000)
            cases+=1
    for shape in ['alias_again','malformed','below']:
        facts=[f.Fact(i,number)for i,number in enumerate((0,0,1,2))]
        rows=[i.materialise()for i in facts]
        rows[2]['id']=facts[0].clean()['mint']
        if shape=='alias_again':rows[3]['id']=facts[2].clean()['mint']
        if shape=='malformed':del rows[2]['mint1']
        if shape=='below':rows[2]['tvl']=0
        expected=f.expected(rows,[]if shape=='alias_again'else facts[-1:])
        demand(verify_result(screen(rows,pages.BASE),expected))
        cases+=1
    return cases

def pinned_examples():
    # Entirely in memory. No operational marker or snapshot file is read or written.
    out,start=example()
    P=HERE.parent
    names={P/name:b'placeholder' for name in receipt.CORE}
    names[HERE/'Seal.json']=b'synthetic'
    names[Path(receipt.__file__)]=b'receipt'
    freeze=encode(dict(inputs={n:digest(names[P/n])for n in receipt.CORE},
                    clock=receipt.CLOCK,review={'independent/Seal.json':digest(b'synthetic')},freeze_ms=start-40))
    pin=digest(freeze)
    claim=encode(dict(pin=pin,claimed_ms=start))
    out.update(claim_sha256=digest(claim),source_sha256=pin)
    snapshot=encode(out)
    names.update({P/'Claim.json':claim,P/'Freeze.json':freeze,P/'Snapshot.json':snapshot})
    with patch.object(receipt,'get',side_effect=lambda x:names[x]):
        positive=receipt.inspect(pin,digest(snapshot))
        demand(positive['distinct_base_mints']==1379 and positive['order_authority'] is False)
        errors=0
        for p in names:
            if p==Path(receipt.__file__):continue
            old=names[p]
            names[p]+=b' '
            try:receipt.inspect(pin,digest(snapshot))
            except ValueError:errors+=1
            else:raise AssertionError('modified source admitted')
            names[p]=old
    return errors

if __name__=='__main__':
    demand(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__)
    result=dict(synthetic=True,aliases=collisions(),pinned_denials=pinned_examples(),
                 files={f.name:digest(receipt.get(f)) for f in [Path(__file__),HERE/'receipt.py',HERE.parent/'screen.py',HERE.parent/'visit.py']})
    demand(not blocked)
    target=HERE/('Aliases-'+result['files']['screen.py'][:12]+'.json')
    b=encode(result)
    if not target.exists():
        with target.open('xb')as out:out.write(b)
    demand(receipt.get(target)==b)
    print(target.name,result['aliases'],result['pinned_denials'],digest(b))
