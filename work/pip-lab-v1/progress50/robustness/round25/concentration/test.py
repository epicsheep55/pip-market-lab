import json
from decimal import Decimal as D
from module import PAIRS, check


def sample():
    accounts, sales, reviews = [], [], []
    for w, feed, mode in PAIRS:
        for micro in ("0", "200"):
            base = dict(window=w, signal=feed, execution=feed, mode=mode, micro=micro)
            cash = D(8)
            extra = micro == "200"
            for i in range(6):
                info = dict(**base, decision=str(i), symbol="A")
                skip = i == (4 if extra else 5)
                reviews.append(dict(**info, status="busy" if skip else "bought"))
                if skip:
                    continue
                units = D("0.49" if extra and i in (1, 3) else "0.5")
                later = extra and i in (2, 3)
                price = D("1.08" if later else "1.04")
                fee = D("0.0002" if extra else "0")
                debit = units * D("1.001") + fee
                credit = units * price * D("0.999") - fee
                net = credit - debit
                cash += net
                sales.append(dict(**info, entry="t1", exit="t3" if later else "t2",
                                  reason="time", units=str(units), extended="0", buy="1",
                                  sell=str(price), debit=str(debit), credit=str(credit), net=str(net)))
            accounts.append(dict(**base, missing="0", unresolved="0", sales="5", cash=str(cash)))
    return accounts, sales, reviews


a, s, r = sample()
result = json.loads(json.dumps(check(a, s, r)))
assert result["passed"] and result["checked"] == 8
for row in result["pairs"]:
    assert row["counts"] == dict(same=1, size=1, exit=1, both=1, only0=1, only200=1)
    assert D(row["dollars"]["same"]) == D("-0.0004")
    assert D(row["dollars"]["only0"]) == D("0.01898")
    assert D(row["dollars"]["only200"]) == D("0.01858")
    assert D(row["delta"]) == D("0.0368012")


def rejected(accounts=a, sales=s, reviews=r):
    assert check(accounts, sales, reviews)["passed"] is False


rejected(accounts=a[:-1])
rejected(accounts=a + [a[0]])
rejected(accounts=[dict(a[0], missing="1")] + a[1:])
rejected(accounts=[dict(a[0], unresolved="1")] + a[1:])
rejected(accounts=[dict(a[0], cash="8")] + a[1:])
rejected(sales=s + [s[0]])
rejected(sales=[dict(s[0], credit="0.51")] + s[1:])
rejected(sales=[dict(s[0], micro="")] + s[1:])
rejected(reviews=r[1:])
rejected(reviews=[dict(r[0], status="busy")] + r[1:])
print("11 synthetic checks passed")
