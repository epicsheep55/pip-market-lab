"""Trace existing shortlist behavior on invented inputs. No app imports."""
import ast
from hashlib import sha256
from pathlib import Path
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[3] / 'outputs' / 'crypto_consensus' / 'data' / 'feeds.py'


def check():
    # Reuse the isolated definitions and inputs already tested by the rotation reader.
    rotation = runpy.run_path(str(HERE / 'months/round3/check.py'))
    ops, _ = rotation['load']()
    sample, now = rotation['sample'], rotation['NOW']
    tree = ast.parse(SOURCE.read_text(encoding='utf-8-sig'))
    names = {'_shortlist','_flow_size','_trade_room','_cost_hint'}
    nodes = [f for f in tree.body if isinstance(f,ast.FunctionDef) and f.name in names]
    assert len(nodes) == len(names)
    part = ast.Module(nodes, [])
    assert not any(isinstance(x, (ast.Import,ast.ImportFrom)) for x in ast.walk(part))
    # Synthetic chart and cost hints are held constant. This test cannot assess
    # live trigger validity, fee feasibility, seller data or route availability.
    ops.update(time=SimpleNamespace(time=lambda:now), ENTRY_READY='ready',
               entry_signal=lambda c: ('ready',), fee_room=lambda c,p: False,
               _lower_cost_pump=lambda c,p: False)
    exec(compile(part, '<offline shortlist>', 'exec'),ops)
    shortlist = ops['_shortlist']
    weak = sample(0, surge=False, thin=True)
    assert not ops['_entry_hint'](weak, now)
    assert shortlist([weak], 3, 1, {}, funded_search=True) == [weak]

    # The last slot should rotate through the ready candidates. Preserve
    # a regular leader and the first exact-pool recheck for these three turns.
    leader = sample(1, surge=True)
    pool = [leader] + [sample(i, surge=False) for i in range(2,6)]
    retry = pool[1]
    reviewed = {}
    visited = set()
    for cycle in (1,2,3):
        chosen = shortlist(pool,3,cycle,reviewed,rechecks=((retry.mint,retry.pair),),funded_search=True)
        assert len(chosen) == 3 and chosen[:2] == [leader,retry]
        visited.add(chosen[2].mint)
    assert len(visited) == 3

    many = [sample(i, surge=False) for i in range(9)]
    limit_counts = [len(shortlist(many,n,2,{},funded_search=True)) for n in (0,1,3,6,9)]
    assert limit_counts == [0,1,3,6,6]
    # On odd turns a previously unmeasured signal can occupy the final
    # research slot, even over a less recently reviewed viable pool.
    warming = pool[-1]
    warming.volume_median_5m = None
    warming.volume_windows = 2
    assert ops['_warming_lead'](warming,now)
    odd = shortlist(pool,3,3,{warming.mint:2},rechecks=((retry.mint,retry.pair),),funded_search=True)
    even = shortlist(pool,3,4,{warming.mint:2},rechecks=((retry.mint,retry.pair),),funded_search=True)
    assert warming in odd and warming not in even
    # Follow a recovered pool through both functions. Compare the same batch
    # once with the first timestamp repeated, then with a genuinely new one.
    # Counts are derived after selection, with no state written to the pool.
    fixture = runpy.run_path(str(HERE / 'examples.py'))['fixture']
    transitions = []
    for newer in (False, True):
        target = sample(0, newer=newer, surge=True)
        four = [target] + [sample(i, surge=False) for i in range(1,4)]
        key = (target.mint, target.pair)
        prior = {key: ops['LastReview'](at=now-45, reason='three missing signals',
            price=1, volume=1800, liquidity=60_000, venue='pumpswap',
            quote_mint='synthetic', repeated=True, observed_at=now-60,flow_shortfall=True)}
        reduced, deferrals = ops['_rotate'](four, 3, prior, (), now, funded_search=True)
        chosen = shortlist(reduced, 3, 1, {}, funded_search=True)
        before = [x.mint for x in chosen]
        assert len(chosen) == 3 and (target in chosen) == newer
        assert (chosen[0] is target) == newer
        counts = fixture(len(four),'selection',selection=dict(
            repeat_deferred=deferrals, outside_final_shortlist=len(reduced)-len(chosen)))
        assert before == [x.mint for x in chosen]
        assert counts['demand'] == 'unknown' and counts['reader_handoffs'] is None
        transitions.append([len(reduced), deferrals, len(chosen), int(target in chosen)])
    assert transitions == [[3,1,3,0],[4,0,3,1]]
    return dict(source_ast_sha256=sha256(ast.dump(part).encode()).hexdigest(),
                timestamp_control=transitions,
                weak_singleton_shortlisted=1, distinct_last_slots=3,
                shortlisted_by_limit=dict(zip(('0','1','3','6','9'),limit_counts,strict=True)),
                warming_selected_odd_even=[True,False])


if __name__ == '__main__':
    print(check())
