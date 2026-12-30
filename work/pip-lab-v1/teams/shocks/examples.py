"""Pre-score synthetic cases for PIP-210. No market data loaded."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import H, NAMES, start, checked_inputs, original_rules, require
from model import (COST, START, TICKET, CEILING, Position, credit, pnl, permitted, observation,
                   review, replay, exit_rule, peer_result, passive_schedule, recheck_kept)

BASE = start('2025-12')


def bar(op=100., close=None, low=None, buyer=40., total=100.):
    close = op if close is None else close
    return op, max(op, close), min(op, close) if low is None else low, close, total, 100, buyer


def shock():
    history = {}
    for i, s in enumerate(NAMES):
        records = {h: bar() for h in range(BASE-168*H, BASE+72*H, H)}
        if i < 5:
            records[BASE-3*H] = bar(100., 95.)
        records[BASE-2*H] = bar(95., 95., buyer=70. if i < 4 else 45.)
        records[BASE-H] = bar(95., 95., buyer=70. if i < 4 else 45.)
        history[s] = records
    return history


def fake_rules(hours, picks):
    return {BASE+t*H: dict(recovery=picks.get(t, []), adaptive=picks.get(t, [])[:1],
                           peer={}, state={s: dict(before=110., old_share=.4, new_share=.6) for s in NAMES})
            for t in range(0, hours, 6)}


def synthetic():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, 'Python 3.12 -B')
    checked_inputs()
    rules = original_rules()
    # An exact decline of 5/7 qualifies. Shares are weighted by traded quote volume.
    x = shock()
    a = review(x, BASE, rules)
    assert a['complete'] and a['broad'] and a['falling']==5
    assert a['recovery']==list(NAMES[:4]) and list(a['peer'].values()) == [NAMES[4]]*4
    x[NAMES[0]][BASE] = bar(1., 10000., low=.001, buyer=0.)
    x[NAMES[0]][BASE+H] = bar(5000., buyer=1.)
    assert review(x, BASE, rules) == a
    x[NAMES[4]][BASE-3*H] = bar()
    assert not review(x, BASE, rules)['broad']
    x[NAMES[4]][BASE-3*H] = bar(100., 95.)
    del x[NAMES[6]][BASE-167*H]
    assert not review(x, BASE, rules)['complete'] and review(x, BASE, rules)['recovery']==[]
    x = shock()
    x[NAMES[0]][BASE-2*H] = bar(95., buyer=100., total=500.)
    assert NAMES[0] not in review(x, BASE, rules)['recovery']
    x[NAMES[0]][BASE-2*H] = bar(95., buyer=30.)
    assert NAMES[0] not in review(x, BASE, rules)['recovery']
    for i in range(3, 27):
        x[NAMES[0]][BASE-i*H] = bar(95., buyer=50.)
    assert NAMES[0] not in review(x, BASE, rules)['recovery']
    x = shock()
    x[NAMES[0]][BASE-H] = bar(99., buyer=90.)
    assert NAMES[0] not in review(x, BASE, rules)['recovery']
    assert pnl(1.03, 'higher') < 0 < pnl(1.031, 'higher')
    assert pnl(1., 'standard') == -8678 and pnl(1., 'higher') == -18585
    assert min(pnl(1., c) for c in COST) == pnl(1., 'higher')
    assert permitted(6_262_000, 626200, 626200)
    assert not permitted(6_261_999, 626200, 626200)
    assert not permitted(START, 626199, 626200)
    assert not permitted(10*CEILING+10, 10*CEILING, CEILING+1)
    # Opening gaps override a stop. Scheduled sale ignores that hour's low.
    p = Position(BASE, NAMES[0], 100.)
    assert exit_rule(p, BASE+H, bar(low=85.), BASE+80*H, True)==('stop','low',.85)
    assert exit_rule(p, BASE+H, bar(low=85.01), BASE+80*H, True) is None
    assert exit_rule(p, BASE+3*H, bar(70.), BASE+80*H, True)==('stop','open',.7)
    assert exit_rule(p, BASE+25*H, bar(80.,low=40.), BASE+80*H, True)==('time','open',.8)
    assert exit_rule(p, BASE+25*H, bar(110.,low=40.), BASE+80*H, True)==('time','open',1.1)
    assert exit_rule(p, BASE+H, bar(low=80.), BASE+80*H, False) is None
    # Entry-bar and later stop, simultaneous openings, no same-hour slot reuse.
    x = shock()
    x[NAMES[0]][BASE+H] = bar(low=85.)
    x[NAMES[1]][BASE+6*H] = bar(70., low=60.)
    x[NAMES[2]][BASE+25*H] = bar(105.,low=1.)
    picks = {0:list(NAMES[:4]), 6:list(NAMES[1:5]), 12:[NAMES[4]], 30:[NAMES[6]]}
    choices = fake_rules(50, picks)
    core, d, ledger, monthly, purchases = replay(x, choices, BASE, BASE+50*H, 'recovery', 'standard')
    assert core['decisions'][0][2] == ['order','order','order','full']
    assert core['decisions'][1][2] == ['held','held','order','full']
    assert core['decisions'][2][2] == ['order']
    assert core['decisions'][5][2] == ['late']
    assert d['peak_open'] == 3 and d['sales'] == 5 and d['stops'] == 2 and d['opening_gaps'] == 1
    assert ledger[0]['ratio']==.85 and ledger[1]['ratio']==.7 and ledger[2]['ratio']==1.05
    assert d['position_hours'] == 1+5+3*24 and d['paired']['no_peer'] == 5
    assert START + core['net'] == d['end'] == monthly[-1]['closing_free']
    assert passive_schedule('first', BASE, purchases)=={BASE: list(NAMES[:3])}
    assert d['omissions']['sale']['positive_contributor'] == 2
    assert d['omissions']['sale']['omitted'] == 1 and d['omissions']['sale']['funded']
    assert d['closed_net'] == d['gross']-d['fixed']-d['proportional']
    sol = replay(x, choices, BASE, BASE+50*H, 'sol', 'higher')
    assert sol[1]['sales'] == 1 and sol[1]['position_hours']==48
    first = replay(x, choices, BASE, BASE+50*H, 'first', 'standard', purchases)
    assert first[1]['sales'] == 3 and first[1]['stops']==0 and first[1]['position_hours']==3*48
    cash = replay(x, choices, BASE, BASE+50*H, 'cash', 'standard')
    assert cash[0]['net']==0 and cash[1]['marked_fall']['maximum']==0
    adaptive = replay(x, choices, BASE, BASE+50*H, 'adaptive', 'lower')
    assert adaptive[1]['peak_open']==1 and adaptive[0]['decisions'][2][2]==['full']
    # Opening exits precede intrahour exits regardless of alphabetical order.
    x = shock()
    x[NAMES[0]][BASE+3*H] = bar(low=75.)
    x[NAMES[1]][BASE+3*H] = bar(80.)
    clash = replay(x, choices, BASE, BASE+50*H, 'recovery', 'standard')
    assert [sale[1] for sale in clash[0]['sales'][:2]] == [NAMES[1], NAMES[0]]
    # Unknown price is never silently passed. Entry cancellation and halted paths differ.
    x = shock()
    one = fake_rules(50, {0:[NAMES[0]]})
    del x[NAMES[0]][BASE+H]
    cancellation = replay(x, one, BASE, BASE+50*H, 'recovery','standard')
    assert cancellation[1]['counts']['missing_entry']==1 and cancellation[0]['net']==0
    assert peer_result(x[NAMES[0]], BASE, NAMES[0], BASE+50*H, 'lower') is None
    for hour, reason in ((5,'missing_held'),(25,'missing_exit')):
        x = shock()
        del x[NAMES[0]][BASE+hour*H]
        missing = replay(x, one, BASE, BASE+50*H, 'recovery', 'standard')
        assert missing[0]['net'] is None and missing[1]['unresolved']['reason']==reason
        passive = replay(x, one, BASE, BASE+50*H, 'three','standard')
        assert passive[0]['net'] is None
    # Accepted rule can run out of budget with cash still positive.
    x = shock()
    calendar = fake_rules(72, {t:list(NAMES[:3]) for t in range(0,72,6)})
    for t in range(2, 72, 6):
        for s in NAMES[:3]:
            x[s][BASE+t*H] = bar(10.)
    fallen = replay(x, calendar, BASE, BASE+72*H, 'recovery', 'higher')
    assert 0 < fallen[1]['end'] < 6_324_000 and fallen[1]['counts']['budget'] > 0
    print('Synthetic timing, admission, stop, omission, missing-price and cash checks passed.')


if __name__ == '__main__':
    synthetic()
