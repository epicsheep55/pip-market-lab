"""Independent final timeout-guard replay. Byte streams exist only in memory."""
import ast
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
NEXT = HERE.parents[1]
PREV = HERE.parent / 'regression'
SECOND = '0df3f195bb7208b14bfe6148fdf543fefe6516d114ff7b6aaa75e005ea10757b'
FINAL = '19799233d57dd5198de0454b4f9bab27544c0b4469412d7ab3d245b877e2afb6'


def require(ok, message):
    if not ok:
        raise ValueError('PIP-466 final replay mismatch: ' + message)


def load_second(env):
    text = (NEXT / 'second/review_memory.py').read_text(encoding='utf-8-sig')
    require(sha256(text.encode()).hexdigest() == SECOND, 'second guard')
    require((NEXT / 'second/Proposal.patch').read_text(encoding='utf-8') ==
            (HERE / 'Guard-0df3f195.patch').read_text(encoding='utf-8'), 'saved patch')
    tree = ast.parse(text)
    tree.body = [n for n in tree.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
    ops = env.copy()
    exec(compile(tree, '<isolated second guard>', 'exec', dont_inherit=True), ops)
    return ops


def vetoes(h, env, versions):
    record, replay = h['record'], h['replay']
    guard, macro = 'RUG_GUARD', 'MACRO_CHIEF'
    prior = record(env, 0, (), hard=True)
    keys = (guard, macro, 'POSITION_SIZER', 'unrelated')
    total = 0
    changes = [0] * len(versions)
    valid = []
    for g, m in product(('NO','YES'), repeat=2):
        row = record(env, 30)
        for vote in row['votes']:
            if vote['agent'] in (guard, macro):
                vote['vote'] = g if vote['agent'] == guard else m
        row['yes'] = sum(v['vote']=='YES' for v in row['votes'])
        expected = tuple(k for k, v in ((guard,g),(macro,m)) if v == 'NO')
        for size in range(4):
            for presented in product(keys, repeat=size):
                total += 1
                row['vetoes'] = presented
                eligible = g == 'NO' and presented == expected
                entries = [replay(ops, [prior,row], 60) for ops in versions]
                for i, entry in enumerate(entries):
                    changes[i] += int(entry != entries[0])
                if eligible:
                    require(entries[-1] and entries[-1]['at'] == h['START'] and
                            entries[-1]['reason'] == h['HARD'], 'proper veto order')
                    valid.append(list(presented))
                else:
                    require(entries[-1] == entries[0], 'unexpected veto list changed behavior')
    require(len(valid) == 2 and total == 340 and changes[-1] == 2, 'veto count')
    return dict(trials=total, changed_vs_baseline=changes, matched_timeout_lists=valid)


def timing(h, env, ops):
    start, key, record, replay = (h[k] for k in ('START','KEY','record','replay'))
    hard = [record(env,0,(),hard=True)]
    soft = [record(env,0,()),record(env,30,())]
    def penalty(item, end, **changes):
        if not item:
            return 0
        evidence = record(env,end)['evidence']
        evidence.update(changes)
        if (evidence['mint'],evidence['pair']) != key:
            return 0
        return ops['LastReview'](**item).penalty(env['Candidate'](**evidence),start+end)

    def running(rows, end):
        history = {}
        for row in rows:
            now = row['at']
            history = {k:v for k,v in history.items() if 0 <= now-v.at <= ops['LOOKBACK']}
            ops['remember'](history,row,now)
        current = {k:v for k,v in history.items() if 0 <= start+end-v.at <= ops['LOOKBACK']}
        if key not in current:
            return 0
        probe = env['Candidate'](**record(env,end)['evidence'])
        return current[key].penalty(probe,start+end)

    paths = {}
    for name, seed, at, limit, expected in [('hard',hard,0,300,2),('soft',soft,30,110,1)]:
        observations = []
        for age in (60,limit,limit+1,600,601):
            end = at+age
            rows = seed + [record(env,t) for t in (60,90,130,295,590) if t <= end]
            cold = replay(ops,rows,end)
            plain = replay(ops,seed,end)
            require(cold == plain, 'outage changed original timer')
            active = running(rows,end)
            require(active == penalty(cold,end) == (expected if age <= limit else 0),
                    'restart or timer ' + name)
            observations.append([age, active])
        paths[name] = observations
    item = replay(ops, hard+[record(env,60)], 70)
    mismatches = [dict(observed_at=start+70-121), dict(observed_at=start+71), dict(source='mock'),
                  dict(mint='alt'),dict(pair='alt'),dict(dex_id='alt'),dict(quote_mint='alt')]
    require(penalty(item,70)==2, 'fresh control')
    require(all(penalty(item,70,**changes)==0 for changes in mismatches), 'mismatched current snapshot')
    return dict(penalties_by_age=paths, mismatched_or_stale_current_penalties=0, mismatches_tested=len(mismatches))


def bad_sources(h,env,base,final):
    record, replay = h['record'], h['replay']
    prior = record(env,0,(),hard=True)
    outage = record(env,60)
    controls = [
        ('record','source','mock'),('record','roster','old'),('record','at',h['START']-650),
        ('record','at',h['START']-1),('record','at',h['START']+90),
        ('evidence','observed_at',h['START']-61),('evidence','source','mock'),
        ('evidence','pair','different'),('evidence','quote_mint',' '),
        ('evidence','notes',(h['TIMEOUT'],h['TIMEOUT'])),('evidence','dev_dumps',False),
        ('evidence','migration_verified',0),('evidence','dex_id',{}),
        ('evidence','largest_pct',False),('record','vetoes',42),
    ]
    for kind,key,value in controls:
        row = deepcopy(outage)
        target = row if kind == 'record' else row['evidence']
        target[key] = value
        entries = [replay(op,[prior,row],70) for op in (base,final)]
        require(entries[0] == entries[1], 'unexpected change on ' + key)
    return len(controls)


def build():
    require(sys.version_info[:2] == (3,12), 'Python 3.12')
    h = runpy.run_path(str(PREV/'check.py'))
    old = h['build']('first')
    require(old == json.loads((PREV/'Counts.json').read_text(encoding='utf-8')), 'original proof')
    env, _ = h['helpers']()
    base, _ = h['load'](env,'baseline')
    first, _ = h['load'](env,'first')
    second = load_second(env)
    final, actual = h['load'](env,'candidate')
    require(actual == FINAL, 'final source hash')
    suite = [old['findings']] + [h['challenge'](env,base,v) for v in (second,final)]
    require([len(x['changed_controls']) for x in suite] == [10,0,0], 'ordinary controls')
    require(all(len(x['supported'])==3 and x['valid_rejection_after_outage'] for x in suite), 'timeout support')
    clocks = [timing(h,env,ops) for ops in (second,final)]
    require(clocks[0] == clocks[1], 'timing compatibility')
    return dict(revisions=[SECOND,FINAL], order=['baseline','first','second','final'],
                original_controls=27, first_second_final_differences=[10,0,0],
                supported_timeout_types=3, valid_rejection_after_outage=True,
                vetoes=vetoes(h,env,[base,first,second,final]),
                extra_stale_or_malformed_controls_unchanged=bad_sources(h,env,base,final),
                timing=clocks[-1], restart_matched=True, disk_journals=0)


def serialized():
    return json.dumps(build(),indent=2)+'\n'


if __name__ == '__main__':
    require(serialized() == (HERE/'Counts.json').read_text(encoding='utf-8'), 'saved comparison')
    print('PIP-466 verified original, second and final guards, archive replay and veto controls.')
