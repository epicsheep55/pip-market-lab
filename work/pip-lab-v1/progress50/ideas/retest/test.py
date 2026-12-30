from rule import choose


def path(breakout, retest, confirmation, ceiling=100.0):
    return (ceiling,) * 165 + (float(breakout), float(retest), float(confirmation))


flat = (100.0,) * 168
rise = tuple(float(i) for i in range(1, 169))
fall = rise[::-1]
mid = path(104, 102, 103)
touch = path(104, 100, 101)
scaled = path(208, 200, 202, 200.0)
cases = [
    ("flat", {}, None, None),
    ("continuous rise", {"BTC": rise}, "BTC", None),
    ("continuous fall", {"BTC": fall}, None, None),
    ("breakout equals ceiling", {"ETH": path(100, 100, 101)}, None, None),
    ("lost support", {"ETH": path(104, 99.99, 110)}, None, None),
    ("too shallow", {"ETH": path(104, 102.01, 110)}, None, None),
    ("no bounce", {"ETH": path(104, 101, 101)}, None, None),
    ("fall after retest", {"ETH": path(104, 101, 100)}, None, None),
    ("halfway", {"SOL": mid}, None, "SOL"),
    ("exact touch", {"XRP": touch}, "BNB", "XRP"),
    ("lower than breakout", {"TAO": path(104, 101, 102)}, None, "TAO"),
    ("old high excluded", {"BTC": flat[:140] + (105.0,) + mid[-27:]}, None, "BTC"),
    ("first high included", {"BTC": flat[:141] + (105.0,) + mid[-26:]}, None, None),
    ("last high included", {"BTC": flat[:164] + (105.0,) + mid[-3:]}, None, None),
    ("percentage wins", {"ETH": scaled, "ZEC": path(104, 100, 101.5)}, "ETH", "ZEC"),
    ("invalid rebound ignored", {"BNB": path(104, 99, 150), "SOL": mid}, "BNB", "SOL"),
    ("alphabetical tie", {"BTC": touch, "XRP": scaled}, "XRP", "BTC"),
]
for label, inputs, original, expected in cases:
    data = {name: inputs.get(name, flat) for name in ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")}
    assert all(len(series) == 168 and min(series) > 0 for series in data.values())
    before = data.copy()
    result = choose(data, original)
    assert result == expected, (label, result, expected)
    assert data == before, label
print(f"{len(cases)}/{len(cases)} synthetic choices passed with unchanged histories")

checks = 0
accepted = 0
for first in range(99, 106):
    for second in range(99, 106):
        for third in range(99, 106):
            qualifies = first > 100 and 100 <= second <= (first + 100) / 2 and third > second
            series = dict.fromkeys(("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), flat)
            series["TAO"] = path(first, second, third)
            picked = choose(series, None)
            assert picked == ("TAO" if qualifies else None), (first, second, third, picked)
            checks += 1
            accepted += int(qualifies)
print(f"{checks} three-close combinations matched midpoint formula, {accepted} qualified")
