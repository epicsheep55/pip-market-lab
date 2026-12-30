"""PIP-388 synthetic examples. No market or prior nomination inputs."""
from decimal import Decimal as D


def test(gate):
    names = gate["SYMS"]
    choose = gate["evaluate"]
    tested = 0

    def check(condition):
        nonlocal tested
        if not condition:
            raise AssertionError(tested + 1)
        tested += 1

    def path(events, boost_at=None, boosted=()):
        book = {s: [D(100)] * 144 for s in names}
        for i in range(24):
            for s in names:
                change = events.get(i, {}).get(s, 0)
                if boost_at == i and s in boosted:
                    change += 40
                book[s].append(book[s][-1] + change)
        return book

    def expected(rises, downs, counts, highest, ties, winner):
        points = {s: counts.get(s, 0) for s in names}
        return dict(rising=rises, down_hours=downs, **points, maximum=highest, ties=ties, winner=winner)

    flat = path({})
    check(choose(flat) == expected(0, 0, {}, 0, 7, ""))
    check(choose(path({}, 0, names)) == expected(7, 0, {}, 0, 7, ""))
    for name in names:
        other = [s for s in names if s != name]
        shock = {s: -1 for s in other[:4]}
        shock[name] = 1
        for i in range(24):
            # An upward move at any one of the 24 intervals, including both ends.
            fixture = path({i: shock}, (i + 1) % 24, other[:3])
            check(choose(fixture) == expected(4, 1, {name: 1}, 1, 1, name))
        # Three risers veto the winner but leave every diagnostic intact.
        check(choose(path({6: shock}, 0, other[:2])) == expected(3, 1, {name: 1}, 1, 1, ""))
        weak = {**shock, other[3]: 0}
        check(choose(path({6: weak}, 0, other[:3])) == expected(4, 0, {}, 0, 7, ""))
        # The winner may fall over the day even when others rose.
        check(choose(path({0: {name: -4}, 23: shock}, 4, other[:4])) ==
              expected(4, 1, {name: 1}, 1, 1, name))
        tied = {**shock, other[4]: 1}
        check(choose(path({12: tied}, 0, other[:4])) ==
              expected(6, 1, {name: 1, other[4]: 1}, 1, 2, ""))
        check(choose(path({12: tied, 20: shock}, 0, other[:4])) ==
              expected(6, 2, {name: 2, other[4]: 1}, 2, 1, name))
        check(choose(path({i: shock for i in range(24)})) ==
              expected(1, 24, {name: 24}, 24, 1, ""))
        # D-26 to D-25 is never part of the score.
        fixture = path({}, 10, names)
        for s in names:
            fixture[s][-26] -= shock.get(s, 0)
        check(choose(fixture) == expected(7, 0, {}, 0, 7, ""))
    declines = {s: -1 for s in names}
    check(choose(path({0: declines}, 1, names)) == expected(7, 1, {}, 0, 7, ""))
    small = path({0: {s: -1 for s in names[:4]}}, 3, names[:4])
    for j in range(1, 25):
        small["XRP"][-j] = D("100.0000000000000000000000000000000000001")
    check(choose(small) == expected(5, 1, {"XRP": 1}, 1, 1, "XRP"))
    invalid = [{}, {**flat, "OTHER": flat["ETH"]}, {**flat, "ETH": flat["ETH"][:-1]},
               {**flat, "ETH": [D(100)] * 169}]
    for bad in (D("NaN"), D(0), D(-1), D("Infinity"), 1.0):
        invalid.append({**flat, "BTC": [bad, *flat["BTC"][1:]]})
    for book in invalid:
        try:
            choose(book)
        except ValueError:
            check(True)
        else:
            raise AssertionError("Accepted invalid history")
    return tested
