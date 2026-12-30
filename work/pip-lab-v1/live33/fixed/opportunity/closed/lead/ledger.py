"""PIP-490. Post-watch accounting and two synthetic ranking inputs with the same selections."""
import ast
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box


FIXED = Path(__file__).resolve().parents[3]
LAB = FIXED / 'operator/study'
STAGE = FIXED / 'operator/trial02'


def checked(path, digest):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, path
    return raw


def evidence():
    seals = json.loads(checked(LAB / 'Seals.json',
        'c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8'))
    packets = {name: json.loads(checked(LAB / 'one' / name, pin)) for name, pin in seals.items()}
    original, detail = packets['Research.json'], packets['Detail.json']
    assert not detail['authorization'] and not detail['halt']
    checked(LAB / 'Registered.md', original['plan'])
    checked(LAB / 'release.py', original['code'])
    checked(FIXED / 'execution/screen/public_safety.py', original['pins']['safety'])
    helper = checked(FIXED / 'opportunity/discovery/discover.py', original['pins']['discover'])
    manifest = json.loads(checked(STAGE.with_suffix('.json'), original['trial']))
    sources = {file: checked(STAGE / file, manifest[file]) for file in (
        'core/models.py', 'data/feeds.py', 'agents/common.py', 'agents/risk.py')}
    joined = []
    previous = seals['Research.json']
    for name in ('Round1.json', 'Round2.json', 'Round3.json'):
        segment = packets[name]
        assert segment['previous'] == previous and segment['halt'] is None
        joined.extend(segment['cycles'])
        previous = seals[name]
    assert detail['terminal'] == previous and joined == packets['Observations.json']['cycles']
    return joined, detail, helper, sources


def account(cycles, detail):
    assert [x['position'] for x in cycles] == list(range(1, 13))
    assert len(detail['diagnostics']) == len(detail['details']) == 36
    visits, coins, pools, first, slots, counts = defaultdict(list), {}, {}, {}, Counter(), Counter()
    ranked, through, offset = [], [], 0
    for cycle, screen in zip(cycles, detail['screens'], strict=True):
        p, h = cycle['position'], screen['health']
        assert p == screen['position'] == h['position']
        assert h['state'] == 'partial' and h['invalid'] == h['expired'] == 0
        assert h['ranked'] == h['selected'] == len(cycle['rows']) == 3 and h['slots'] == '1,2,3'
        selected = tuple(r['coin'] for r in cycle['rows'])
        assert len(set(selected)) == 3
        ranked.append((p, h['priced'], selected))
        for slot, row in enumerate(cycle['rows'], 1):
            info, dispatch = detail['diagnostics'][offset], detail['details'][offset]
            offset += 1
            assert slot == row['slot'] == info['slot'] == dispatch['slot']
            assert p == info['position'] == dispatch['position'] and row['selected'] is True
            coin, pool = row['coin'], row['pool']
            assert type(coin) is type(pool) is int and coin > 0 and pool > 0
            assert coins.setdefault(coin, pool) == pool and pools.setdefault(pool, coin) == coin
            flags, issues = info['flags'], info['rug']
            if coin in first:
                assert info['reason'] == 'repeat' and row['preflight'] is None
                assert row['attempt'] is None and dispatch['dispatches'] == 0
                assert not flags and not issues
                slots[slot] += 1
            else:
                first[coin] = (p, slot, info['reason'], issues)
                assert flags['report'] is True and flags['creator_history'] is False
                assert flags['adverse'] is False
                if info['reason'] == 'safety_refused':
                    assert row['preflight'] is False and not flags['safety'] and issues
                    assert not flags['tape_checked'] and not flags['mint']
                    assert row['attempt'] is None and dispatch['dispatches'] == 0
                else:
                    assert info['reason'] == 'assigned' and not issues and flags['safety']
                    assert row['preflight'] is True and row['attempt']['event'] == 'entry_refused'
                    assert dispatch['dispatches'] == 1 and flags['tape_checked'] and flags['recent_sale']
            counts[info['reason']] += 1
            visits[coin].append(p)
        through.append(h['priced'] - len(visits))
    assert counts == dict(repeat=28, assigned=5, safety_refused=3)
    assert slots == {1: 11, 2: 10, 3: 7}
    assert list(map(len, visits.values())) == [12, 7, 8, 1, 1, 3, 3, 1]
    assert len(coins) == len(pools) == 8
    assert {key: row[3] for key, row in first.items() if row[3]} == {
        1: ['largest_refused', 'lp_lock_refused'], 4: ['largest_refused', 'lp_lock_refused'],
        8: ['contract_refused']}
    assert sum(through) == 607 and min(through) == 36
    return ranked, dict(first=first, visits=dict(visits), reasons=dict(counts), repeat_slots=dict(slots),
                        unselected=sum(n-3 for _, n, _ in ranked), unseen_through=sum(through))


def select_functions(helper, sources):
    # Execute only the frozen rank and pure comparison functions. Inputs below are
    # already parsed, fresh and have valid identities represented by abstract integers.
    env = dict(time=Box(time=lambda: 5000), MAX_AGE=120, SKIP=set(), WSOL=-1, USDC=-2,
               mint_address=lambda n: type(n) is int and n != 0)
    def extract(blob, names):
        defs = [n for n in ast.walk(ast.parse(blob)) if isinstance(n, ast.FunctionDef) and n.name in names]
        assert len(defs) == len(names)
        body = [ast.parse('from __future__ import annotations').body[0], *defs]
        exec(compile(ast.Module(body, type_ignores=[]), '<pinned comparison rules>', 'exec'), env)
    extract(sources['agents/common.py'], {'fresh', 'number'})
    extract(sources['data/feeds.py'], {'_count', '_rank', '_entry_hint', '_active_pool',
        '_active_total', '_watch_snapshot', '_directional', '_flow_lead', '_warming_lead', '_shortlist'})
    env.update(f=Box(**env, record_volume=lambda *args: {}), Counter=Counter, replace=replace)
    extract(helper, {'rank', '_identity'})
    return env['rank'], runpy.run_path(str(STAGE / 'core/models.py'))['Candidate']


def counterexample(ranked, helper, sources):
    rank, candidate = select_functions(helper, sources)
    def token(mint, bucket, supported=True):
        volume = (3000, 2200, 1200, 500)[bucket]
        return candidate(mint, '', 1, 5000, pair=100000+mint,
                         dex_id='raydium' if supported else 'other', quote_mint=-2,
                         volume_5m=volume, volume_1h=volume * (6 if bucket < 2 else 12),
                         buys_5m=9, sells_5m=9, age_minutes=2500, liquidity_usd=30000)
    def simulate(many, promote=False):
        state = Box(history={}, _watched={}, reviewed={}, identities={}, client=None, stop=False)
        extra = 0
        for pos, priced, selected in ranked:
            state.position, state.health = pos, {}
            quotes = {coin: token(coin, i) for i, coin in enumerate(selected)}
            for i in range(priced-3):
                new = pos * 1000 + i
                quotes[new] = token(new, 2 if promote and i == 0 else 3, many)
                extra += int(many)
            chosen = rank(state, quotes, {})
            actual = tuple(x.mint for x in chosen)
            assert state.health == dict(expired=0, invalid=0, ranked=3, slots='1,2,3')
            if promote and pos == 2:
                assert actual[:2] == selected[:2] and actual[2] == 2000
                return True
            assert actual == selected
        return extra
    assert simulate(False) == 0 and simulate(True) == 637
    assert simulate(True, True) is True
    return dict(synthetic_matching_screens=12, additional_supported_appearances=[0, 637],
                same_priority_control_replaces_third=True)


def verify():
    cycles, detail, helper, sources = evidence()
    ranked, result = account(cycles, detail)
    result['synthetic'] = counterexample(ranked, helper, sources)
    return result


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
