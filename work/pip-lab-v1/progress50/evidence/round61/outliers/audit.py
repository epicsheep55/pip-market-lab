"""Match completed paths by the frozen PIP-432 definition. No price simulation."""
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext
from itertools import product

CASES = tuple(product(("full","restart"),("kucoin","binance"),("0","200")))
PATH = ("decision","symbol","entry","exit","reason")
HOUR = timedelta(hours=1)


def _require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def _key(r):
    return r["window"],r["feed"],r["micro"]


def _winner(ledgers):
    common = set.intersection(*(set(by_path) for by_path in ledgers.values()))
    minima = {p:min(book[p][0] for book in ledgers.values()) for p in common}
    positive = [p for p,n in minima.items() if n > 0]
    result = dict(matched_paths=len(common), positive_in_all=len(positive),
                  path=None, minimum_net=None, components={})
    if not positive:
        return result
    best = min(positive,key=lambda p:(-minima[p],p[0],p[1]))
    result.update(path=dict(zip(PATH,best,strict=True)),minimum_net=format(minima[best],"f"))
    for case,book in ledgers.items():
        gain, sale_i, review_i = book[best]
        maximum = max(record[0] for record in book.values())
        result["components"]["|".join(case)] = dict(
            net=format(gain,"f"), individual_max=format(maximum,"f"), is_maximum=gain==maximum,
            sale_index=sale_i, review_index=review_i)
    return result


def proof(sales,reviews,accounts,agreement):
    _require(agreement["study"]=="PIP-426" and agreement["hold_hours"]==72
             and agreement["entry_delay_hours"]==1 and agreement["missing"]==agreement["unresolved"]==0,
             "Wrong or incomplete study")
    _require(agreement["verified"]==dict(Accounts=len(accounts),Sales=len(sales),Reviews=len(reviews)),
             "Wrong table lengths")
    balances = {_key(r):r for r in accounts}
    _require(len(accounts)==len(balances)==8 and balances.keys()==set(CASES),"Incomplete case grid")
    books = {case:{} for case in CASES}
    review_counts = dict.fromkeys(CASES,0)
    starts = {c:datetime.fromisoformat("2025-08-01T00:00Z" if c[0]=="full"
                                      else "2026-08-01T00:00Z") for c in CASES}
    end = datetime.fromisoformat("2026-12-01T00:00Z")
    bought = {}
    for i,r in enumerate(reviews):
        key = _key(r)
        _require(key in books and datetime.fromisoformat(r["decision"]) ==
                 starts[key]+6*HOUR*review_counts[key],"Review calendar mismatch")
        review_counts[key] += 1
        if r["status"]=="bought":
            bought[key,r["decision"]] = (i,r["symbol"])
    _require(len(bought)==len(sales),"Missing or extra purchase")

    prior = dict.fromkeys(CASES,"")
    with localcontext() as context:
        context.prec = 50
        for i,row in enumerate(sales):
            key = _key(row)
            path = tuple(row[name] for name in PATH)
            d,s,e,x,reason = path
            claim = bought.pop((key,d),None)
            _require(claim is not None and claim[1]==s and s and d>prior[key],
                     "Reused, reordered or mismatched decision")
            decision,entry,exit_at = map(datetime.fromisoformat,(d,e,x))
            _require(entry==decision+HOUR and entry+72*HOUR<end and
                     ((reason=="time" and exit_at==entry+72*HOUR) or
                      (reason=="stop" and entry<=exit_at<entry+72*HOUR)), "Invalid holding path")
            prior[key]=x
            gain = D(row["net"])
            _require(gain.is_finite() and gain == D(row["credit"])-D(row["debit"])
                     and D(row["units"])>0, "Inconsistent recorded sale")
            books[key][path] = gain,i,claim[0]
        for case,book in books.items():
            account=balances[case]
            _require(review_counts[case]*6*HOUR==end-starts[case]
                     and int(account["sales"])==len(book)>0 and account["missing"]==account["unresolved"]=="0"
                     and D(account["outstanding_debit"])==0 and not account["problem"],
                     "Account coverage mismatch")
            maximum = max(v[0] for v in book.values())
            _require(D(account["cash"])-D(account["no_best"])==max(D(0),maximum),
                     "Largest recorded positive gain disagrees")
        return dict(full=_winner({k:books[k] for k in CASES[:4]}), all_eight=_winner(books),
                    index_basis="Zero-based original input rows, excluding headers.",
                    scope="Decision, symbol, entry, exit and reason must match. Units and prices may "
                          "differ. Each maximum is over that entire case. Repeated periods add no fresh sales.")
