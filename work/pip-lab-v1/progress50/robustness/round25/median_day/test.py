import json
from itertools import product
from decimal import Decimal as D
from module import check


def sample(omit=False):
    accounts, sales = [], []
    for window, fee, feed, mode in product(("full", "restart"), ("0", "200"),
                                           ("kucoin", "binance"), ("daily", "continuation")):
        key = dict(window=window, micro=fee, signal=feed, execution=feed, mode=mode)
        changes = [1, -1, 1, 0] if feed == "kucoin" else [1, -1, -1, 1]
        if mode == "daily":
            changes = [0] * 4
        if omit and (window, fee, feed, mode) == ("restart", "0", "kucoin", "daily"):
            changes = changes[:-1]
        for month, n in enumerate(changes, 8):
            net = D(n) / 100
            sales.append(dict(**key, exit=f"2026-{month:02}-01T00:00Z", debit="0.5",
                              credit=str(D("0.5") + net), net=str(net)))
        total = D(sum(changes)) / 100
        accounts.append(dict(**key, cash=str(8 + total), sales=str(len(changes)),
                             gross=str(total), cost="0", missing="0", unresolved="0"))
    return accounts, sales


a, s = sample()
r = check(a, s, None)
assert r["passed"] and r["checked"] == 16 and json.loads(json.dumps(r)) == r
t = r["results"]["restart/0"]
assert [t[k] for k in ("both_positive", "both_negative", "opposite", "ties")] == [1] * 4
assert t["largest"]["month"] == "2026-10" and D(t["largest"]["abs_gap"]) == D(".02")
assert len(r["results"]["full/0"]["missing"]["binance/daily"]) == 12
partial = check(*sample(True), None)
assert partial["passed"] and partial["checked"] == 15
assert partial["results"]["restart/0"]["missing"] == {"kucoin/daily": ["2026-11"]}
cross = dict(signal="binance", execution="kucoin")
assert check(a + [cross], s + [cross], None) == r
assert not check(a[1:], s, None)["passed"]
assert not check(a + a[:1], s, None)["passed"]
assert not check(a, s + s[:1], None)["passed"]
for field, value in [("net", "0.001"), ("exit", "2026-12-01T00:00Z"), ("exit", "2026-08-01T01:00")]:
    assert not check(a, [dict(s[0], **{field: value})] + s[1:], None)["passed"]
for field, value in [("cash", "8.01"), ("gross", "0.01"), ("sales", "9"), ("unresolved", "1")]:
    assert not check([dict(a[0], **{field: value})] + a[1:], s, None)["passed"]
print("17 synthetic assertions passed")
