"""Compare all rows of the two independently generated paper ledgers."""


def key(r):
    return r["capital"],r["cost"],r["period"],r["rule"]


def compare(lead,independent):
    assert lead["decisions"]==independent["decisions"]
    a={key(r):r for r in lead["cases"]}
    b={key(r):r for r in independent["cases"]}
    assert len(a)==len(b)==36 and a.keys()==b.keys()
    counts=months=0
    usd_diff=dd_diff=0
    for k in a:
        assert len(a[k]["monthly"])==len(b[k]["monthly"])
        months+=len(b[k]["monthly"])
        for row,other in [(a[k],b[k])]+list(zip(a[k]["monthly"],b[k]["monthly"])):
            for field,v in other.items():
                if field=="monthly":
                    continue
                if field in ("cash","closing","fees","turnover","drawdown"):
                    delta=abs(row[field]-float(v))
                    if field=="drawdown":
                        dd_diff=max(dd_diff,delta)
                    else:
                        usd_diff=max(usd_diff,delta)
                    assert delta<(1e-10 if field=="drawdown" else 1e-6),(k,row.get("month"),field,row[field],v)
                    counts+=1
                else:
                    assert row[field]==v,(k,row.get("month"),field,row[field],v)
    assert months==3528
    return dict(decisions=len(lead["decisions"]),cases=len(a),monthly_records=months,
                monetary_and_risk_fields=counts,max_usd_error=f"{usd_diff:.12f}",
                max_drawdown_error=f"{dd_diff:.14f}")
