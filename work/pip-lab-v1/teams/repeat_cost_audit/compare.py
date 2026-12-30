"""Synthetic report comparison. No source observations are opened."""
from copy import deepcopy
import json
from hashlib import sha256
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import report as r


def cases():
    pins=r.source_pins()
    control=json.loads((r.HERE/'Seal.json').read_bytes())['example_hashes']
    table=[]
    for (n,label),blocks in r.samples():
        assert sha256(r.encode(r.serial(blocks))).hexdigest()==control[f'{n}/{label}']
        expected,extra=r.reconstruct(blocks)
        table.append((n,label,blocks,expected,extra))
    assert r.source_pins()==pins
    # Only after computing the independent controls, import the pinned comparator.
    sys.path.insert(0,str(r.OP))
    import ledger,prices
    assert Path(ledger.__file__)==r.OP/'ledger.py' and Path(prices.__file__)==r.HOUR/'prices.py'
    assert r.sha(Path(ledger.__file__))==r.MODEL and r.sha(Path(prices.__file__))==r.PRICES
    fields=forced=0
    examples={}
    for n,label,blocks,expected,extra in table:
        got=ledger.result(deepcopy(blocks))
        fields+=r.o.equal(expected,got)
        forced+=len(extra)
        if label=='stop':
            examples[str(n)]=extra['three_reference_always']
    mutations=[]
    for field in ['deposits','frozen','without_best','fees','bought','hold']:
        estimate=deepcopy(table[1][3])
        record=estimate['plans']['three_reference']['competing']['once']
        record[field]=(record[field] or 0)+1
        try:
            r.o.equal(table[1][3],estimate)
        except ValueError:
            mutations.append(field)
    assert len(mutations)==6 and r.source_pins()==pins
    return dict(pins=pins,method=r.sha(r.HERE/'compare.py'),matched_fields=fields,matrices=len(table),
                simulated_paths=48*len(table),paired_paths=48*len(table),incompatible_pairs=forced,
                excluded_arithmetic_examples=examples,caught_mutations=mutations,
                scope='Synthetic only. Rejected and subsequent forced costs cannot be realized by this account.')


if __name__=='__main__':
    r.o.ensure(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and
               sys.flags.no_site and __debug__,'interpreter')
    result=cases()
    print(r.keep('Comparison.json',result),result['matched_fields'],result['incompatible_pairs'])
