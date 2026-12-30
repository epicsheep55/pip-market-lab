"""PIP-621. Reproduce the sixth dated edition from frozen offline inputs."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
S = HERE.parents[1]
LAB = S.parent
ROAD = LAB / 'pulse33/operator/roadmap'
BASE = '3bde4e8860b817c6314833cfbd5cdc501e16984ea2e2af3281cf0d0d3da28071'
FIRST = '15520f966bd2bea532aec32bf738a26aaa8d95e449c18ee3261a2ea47710eee4'
FINAL = '71f28e8ddd54ced42dbd45376165c5888ef49ba9e0b39b1886f0fe201484b528'


def raw(path, pin):
    blob = path.read_bytes()
    assert sha256(blob).hexdigest() == pin, path.name
    return blob


def load(path, pin):
    return json.loads(raw(path, pin), parse_float=D)


def rows(path, pin):
    return list(csv.DictReader(StringIO(raw(path, pin).decode('utf8'))))


def release():
    old = raw(ROAD/'dec31b/Roadmap.html', BASE).decode()
    draft = raw(ROAD/'dec31c/Roadmap.html', FIRST).decode()
    page = raw(ROAD/'dec31d/Roadmap.html', FINAL).decode()
    expected = draft.replace('00:32 Israel time', '00:33 Israel time').replace(
        'The last two failed a risk check.', 'The other two failed a risk check.').replace(
        '10% each went to BNB, BTC and ETH.', 'we bought BNB, BTC and ETH once, using up to 10% of the starting balance per coin.')
    assert expected == page
    ready = load(ROAD/'dec31d/Ready.json', '8b3d821bb46401089b1e32796522aa31975ce71658a945f23457440deeff040e')
    assert (ready['base'],ready['sha256']) == (BASE,FINAL)
    prior = load(ROAD/'dec31b/Evidence.json', 'b858fd902cd97c58dbf2586745db852137aca7d0e24277b283d58721605e87a2')
    new = load(ROAD/'dec31d/Evidence.json', 'ae2cdafe454100198236aa025389f9fd313e6b1fd166cfd00635bca9b8d4d06c')
    info = new['progress31']
    sprint = info.pop('sprint')
    assert info['id'] == 'dec31d' and info['asof'] == '2026-12-30T22:33:15Z'
    t = datetime.fromisoformat(info['asof'])
    assert (t+timedelta(hours=2)).strftime('%d %b %Y · %H:%M Israel time') in page
    assert datetime.fromisoformat(prior['progress31']['asof']) < t < datetime.fromisoformat('2026-12-31T08:00:00Z')
    prior['progress31'].update(id=info['id'],asof=info['asof'])
    assert new == prior and new['gates'] == [[1,4],[0,1],[0,1],[0,100],[0,4],None]
    assert new['orders'] == new['orders_eligible'] == info['orders'] == sprint['qualified_sales'] == sprint['orders'] == 0
    assert [info[k] for k in ('closes','readings','fixed','news')] == [0]*4
    for name,pin in sprint['sha256'].items():
        assert (S/name).resolve().is_relative_to(S)
        raw(S/name,pin)
    verifier = HERE.parent/'verify.py'
    raw(verifier,'c09520457d60d18dc83c402799f121dbeee97b4bc43cdc24d598b06e5583e5fc')
    checks = runpy.run_path(str(verifier))
    dictionary = load(HERE.parent/'Progress.json','0bae253fce9328850ec604d831975de6881a69d81a71f7831cb7507123a62e39')
    assert checks['sources'](dictionary) == old
    measures = []
    for html in (old,draft,page):
        dom = checks['Measures']()
        dom.feed(html)
        dom.close()
        checks['bind_bars'](dom.rows,dictionary)
        measures.append(dom.rows)
        model = json.JSONDecoder().raw_decode(html.split('const model=',1)[1])[0]
        checks['bind_model'](model,dictionary)
    assert measures[0] == measures[1] == measures[2]
    assert old.split('const model=',1)[1] == page.split('const model=',1)[1]
    links = lambda doc: Counter(re.findall(r'<a href="([^"]+)"',doc))
    assert not (links(old) - links(page))
    added = links(page) - links(old)
    assert sum(added.values()) == 7 and len(added) == 6
    assert added['../Pip-Pulse/Starts.html'] == 2 and '10 team reports' in page
    return page, sprint


def contributions(sprint):
    delivery = load(S/'operator/Delivery.json',sprint['sha256']['operator/Delivery.json'])
    roster = load(S/'operator/Assignments.json',delivery['assignments_sha256'])
    assert roster['seen_running_utc'] == delivery['observed_running_utc'] == '2026-12-30T22:13:48Z'
    assert roster['includes_operator'] is False and roster['additions_to_trading_votes'] == 0
    assert delivery['qualifying_sales_added'] == delivery['orders'] == roster['orders'] == 0
    teams = roster['items']
    assert len(teams) == len({x['area'] for x in teams}) == sprint['reports'] == 10
    assert {t['task'] for t in teams} == {f'PIP-{i}' for i in range(610,620)}
    planned, scopes = {}, set()
    outcomes = (S/'operator/Outcomes.md').read_text('utf8')
    for team in teams:
        assert len(team['workers']) == 4 and f"(../{team['area']}/Review.md)" in outcomes
        planned[team['lead']] = (team['task'],team['area'],'lead')
        scopes.add(team['deliverable'])
        for i,w in enumerate(team['workers']):
            assert w['id'].startswith(team['lead']+'/')
            planned[w['id']] = (team['task'],team['area'],'specialist' if i < 3 else 'challenge')
            scopes.add(w['work'])
    notes = delivery['items']
    assert len(planned) == len(scopes) == len(notes) == delivery['deliveries'] == sprint['assignments'] == 50
    assert Counter(x['role'] for x in notes) == dict(lead=10,specialist=30,challenge=10)
    for field in ('owner','path','sha256'):
        assert len({x[field] for x in notes}) == 50
    for note in notes:
        task, area, role = planned[note['owner']]
        assert (task,role) == (note['task'],note['role'])
        p = S/note['path']
        assert p.resolve().is_relative_to(S/area) and p.suffix == '.md' and not p.is_symlink()
        expected = S/area if role == 'lead' else S/area/note['owner'].split('/')[-1].removeprefix('news_')
        assert p.parent == expected
        text = raw(p,note['sha256']).decode().strip()
        assert text.startswith('#') and len(text) > 180


def market(page):
    sample = LAB/'progress50/steps/amounts'
    a = load(sample/'Agreement.json','1d44a9d5d5f9094a4c09cd5f5a13ca840e0be4df685c40b70b4028ccca2954eb')
    r = load(sample/'Rows.json',a['projection'])
    cutoff = load(sample/'Attempt.json',a['attempt'])['when'] - 90
    stale = [x for x in r if x['at'] < cutoff or (x['migration_at'] is not None and x['migration_at'] < cutoff)]
    missing = [x for x in r if x['at'] >= cutoff and x['migration_at'] is None]
    other = [x for x in r if x not in stale and x not in missing]
    assert (len(r),len(stale),len(missing),len(other)) == (151,147,2,2)
    assert [x['i'] for x in other] == [148,150]
    assert all(x['macro'] is False and x['veto'] is True for x in other)
    assert a['study']['all']['approved'] == 0
    assert 'Of 151 candidates, 147 had already expired' in page
    assert 'Two had incomplete timing. The other two failed a risk check.' in page


def balances(page):
    info = load(S/'creative/Results.json','7440f53e654c9204076f38749a62f7a2feccc170ac5a4e49bc6f58f5ee31587c')
    ledger = rows(S/'creative/Ledger.csv',info['files']['Ledger.csv'])
    gains = [D(r['credit'])-D(r['debit']) for r in ledger if (r['tier'],r['rule'])==('base','candidate')]
    cash = 8 + sum(gains)
    assert len(gains)==6 and info['qualifying_sales']==0 and info['historical_only'] is True
    assert 'Six historical sales took $8 to $' + format(cash,'.4f') in page
    assert 'Without the best gain the balance fell to $' + format(cash-max(gains),'.4f') in page
    assert not info['conditions']['base']['complete_success'] and 'None of those sales counts toward 100' in page
    stock = load(S/'stocks/Replay.json','25b94e48b6f8d9732cff275a8205f7041ec6877ec69ea2b641f86c4a8263c97f')
    assert stock['broker_orders']==stock['eligible_sales']==stock['new_sessions']==0
    regular,gap = [stock['paths']['5'][k] for k in ('defensive','defensive_skip')]
    assert gap['months'][2]['inactive'] and gap['months'][2]['net']==0 and gap['fees']>regular['fees']
    assert stock['start']==40000 and gap['months'][3]['net']!=regular['months'][3]['net']
    simple = sum(r['net'] for r in regular['months'] if r['month']!='2026-10')
    changed = gap['final'] - stock['start']
    assert '$'+format(-simple,',.2f')+' loss' in page
    assert 'lost $'+format(-changed,',.2f')+' at standard costs' in page
    assert 'We chose October after seeing the results.' in page


def calendar(page,sprint):
    folder = S/'operator/cohort'
    published = load(folder/'second/Published.json',sprint['sha256']['operator/cohort/second/Published.json'])
    assert published['sha256']==sprint['calendar']
    raw(folder/'second/Starts.html',sprint['calendar'])
    scenarios = rows(folder/'Starts.csv',published['inputs']['Starts.csv'])
    assert len(scenarios)==560 and all(r['status']=='settled' and int(r['months_at_goal'])<int(r['horizon']) for r in scenarios)
    hold = [r for r in scenarios if r['method']=='Hold' and r['horizon']=='12']
    assert all(r['closed_sales']=='3' and r['required']=='88000' for r in hold)
    sets = {k:{r['start'] for r in hold if r['cost']==k and D(r['ending'])>=88000} for k in ('Base','Stress')}
    starts = {r['start'] for r in hold}
    recent = {date for date in starts if date>='2022-01'}
    both = sets['Base'] & sets['Stress']
    assert len(hold)==144 and len(starts)==sprint['periods']==72 and len(both)==sprint['paired']==11
    assert len(recent)==sprint['recent_starts']==48 and not recent & (sets['Base']|sets['Stress'])
    assert sprint['recent_hits']==0 and all(r['start']<='2021-01' and r['end']>='2021-02' for r in hold if r['start'] in both)
    for claim in ('once, using up to 10% of the starting balance per coin','11 of 72 one-year starts',
                  '$40,000 to at least $88,000 at both fee levels','included January and February 2021',
                  'Of 48 starts from 2022 onward, none reached the target','No test gained $4,000 in every month'):
        assert claim in page


if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    page,sprint=release()
    contributions(sprint)
    market(page)
    balances(page)
    calendar(page,sprint)
    print('dec31d verified',FINAL,'20 unchanged measures, 6 milestones, 50 notes, 10 teams, 0 new eligible sales')
