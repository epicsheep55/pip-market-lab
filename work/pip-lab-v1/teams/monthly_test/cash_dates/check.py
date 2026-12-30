"""Offline checks on event dates, units and coverage. No market data fetching."""
from collections import defaultdict
from csv import DictReader
from datetime import date
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
REG = HERE.parents[1] / 'december_three' / 'Register.csv'
ACTION = HERE / 'Action.csv'
COVER = HERE / 'Coverage.csv'
BEFORE = HERE / 'BeforeCheck.csv'


def read(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        return list(DictReader(f))


def key(r):
    return int(r['year']), r['ticker']


def main():
    assert __debug__
    roster = {key(r): r for r in read(REG) if int(r['rank']) <= 3}
    cover = read(COVER)
    actions = read(ACTION)
    assert len(roster) == len(cover) == 30 and list(roster) == [key(r) for r in cover]
    assert sha256(ACTION.read_bytes()).hexdigest() == '2349b331c338f0bf160121c9b8b068467050c1d0525aaa81ed24092e68b62802'
    before = read(BEFORE)
    assert len(actions) == len(before) == 65
    changed = [(b,a) for b,a in zip(before,actions) if b != a]
    assert len(changed) == 1
    old, new = changed[0]
    assert key(old) == key(new) == (2024,'META')
    assert (old['ex_date'],new['ex_date']) == ('2024-02-22','2024-02-21')
    assert old['pay_date'] == new['pay_date'] == '2024-03-26'
    assert old['cash_per_share'] == new['cash_per_share'] == '0.50'
    assert [(r['ex_date'],r['ticker']) for r in actions] == sorted({(r['ex_date'],r['ticker']) for r in actions})
    grouped = defaultdict(list)
    for r in actions:
        assert key(r) in roster and r['source'].startswith('https://')
        assert roster[key(r)]['start'] < r['ex_date'] <= roster[key(r)]['end']
        assert date.fromisoformat(r['ex_date']).weekday() < 5
        grouped[key(r)].append(r)
    late, same_day, split = [], [], []
    total = payers = 0
    for target in cover:
        origin = key(target)
        shares, n, earned, later = 1, 0, D(0), D(0)
        end = roster[origin]['end']
        for r in grouped[origin]:
            factor, amount, due = int(r['split_factor']), D(r['cash_per_share']), r['pay_date']
            if factor != 1:
                assert factor > 1 and amount == 0 and not due
                shares *= factor
                split.append((r['ticker'],r['ex_date'],factor))
                continue
            assert amount > 0 and due > r['ex_date'] and date.fromisoformat(due).weekday() < 5
            earned += amount * shares
            n += 1
            if due > end:
                later += amount * shares
                late.append((r['ticker'],due))
            elif due == end:
                same_day.append((r['ticker'],due))
        assert n == int(target['dividend_count']), origin
        assert earned == D(target['entitled_usd_per_entry_share']), origin
        assert shares == int(target['end_shares_per_entry_share']), origin
        assert later == D(target['payable_after_exit_usd_per_entry_share']), origin
        total += n
        payers += int(n > 0)
    assert (payers,total) == (17,62)
    assert late == [('LRCX','2021-01-06'),('CARR','2022-02-10'),('OXY','2024-01-16')]
    assert same_day == [('DVN','2022-12-30'),('HES','2023-12-29'),('VST','2025-12-31')]
    assert split == [('FTNT','2022-06-23',5),('NVDA','2024-06-10',10),('PANW','2024-12-16',2)]
    print('30 issuer-years, 17 with cash claims, 62 entitlements, 3 splits, 3 payable after sale, 3 on sale date.')
    for p in [REG, BEFORE, ACTION, COVER, Path(__file__)]:
        print(p.name, sha256(p.read_bytes()).hexdigest())


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without -O for validation.')
    main()
