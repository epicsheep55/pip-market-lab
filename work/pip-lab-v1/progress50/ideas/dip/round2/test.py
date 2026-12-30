from audit import bars, read_bar, t

stamp = t(12)
good = [stamp*1000, '2', '3', '1', '2', '80', (stamp+3600)*1000-1,
        '170', 4, '70', '150', '0']
assert read_bar(good, stamp, 1000) == (2, 3, 1, 2, 170, 4, 150)
for changes in ({0: stamp*1000000}, {6: (stamp+3600)*1000},
                {9: '79', 10: '159'}, {8: 0}, {4: '4'}):
    bad = good.copy()
    for i, value in changes.items():
        bad[i] = value
    try:
        read_bar(bad, stamp, 1000)
    except ValueError:
        pass
    else:
        raise AssertionError(changes)
print('6/6 synthetic checks passed.')

last = {}
gaps = []
for sym, stamp, _ in bars():
    if sym not in last:
        assert stamp == t(7, 25)
    elif stamp != last[sym]+3600:
        assert last[sym] == t(12)-3600 and stamp == t(12, 20, 21)
        gaps.append(sym)
    last[sym] = stamp
assert len(last) == 7 and list(last) == gaps
assert all(x == t(12, 28)-3600 for x in last.values())
print('7/7 exact starts, gap bounds and ends passed.')
