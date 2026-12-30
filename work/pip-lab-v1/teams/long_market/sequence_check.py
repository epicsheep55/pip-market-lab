"""Check the critic's exploratory return reversal and overlap observations independently."""
import csv
import json
import math
import model as m
from run import as_csv, dump, same_or_new

data, _ = m.table()
all_paths = list(csv.DictReader((m.HERE/"Cohorts.csv").open("r", encoding="utf8")))
challenge = json.loads((m.HERE/"independent"/"OrderSensitivity.json").read_bytes())
series, info = [], {}
for g in (40, 50):
    cases = [r for r in all_paths if r['growth']==str(g) and r['strategy']=='Equity' and
             r['cost']=='Base' and not r['removed']]
    study = challenge[str(g)]
    matched = []
    for r in cases:
        y = int(r["start"])
        v = float(r["growth_end"])
        fs = [m.net(data[t], "Equity","Base",True) for t in range(y+g,y+g+20)]
        assert math.isclose(math.prod(fs),math.prod(fs[::-1]), rel_tol=1e-12)
        original = m.payout(v, fs)
        reverse = m.payout(v, fs[::-1])
        assert abs(original["end"] - float(r["end"])) < 1e-5
        assert original["capital_kept"] == int(r["capital_kept"])
        matched.append((y, original["capital_kept"], reverse["capital_kept"]))
        for label in ("largest_start_failing", "smallest_start_passing", "earliest"):
            details = study[label]
            if details["start"] == y:
                assert details["first_payment_year"] == y+g
                assert round(v, 2) == details["draw_start"]
                assert round(v * math.prod(fs),2) == details["no_draw_final"]
                for desc, other in (("chronological",original),("reversed",reverse)):
                    z = details[desc]
                    assert z["closed"] == round(other["end"],2)
                    assert z["paid"] == round(other["paid"],2)
                    assert z["required"] == round(other["required_capital"],2)
                    assert z["retained"] == bool(other["capital_kept"])
                    assert z["full_years"] == other["full"] and z["partial_years"] == other["partial"]
                    assert z["earned_years"] == other["spend_earned"]
        series.append(dict(growth=g,start=y,first_payment=y+g,opening=v,actual_end=original["end"],
                           reverse_end=reverse["end"],actual_full=original["full"],reverse_full=reverse["full"],
                           actual_kept=original["capital_kept"],reverse_kept=reverse["capital_kept"]))
    assert [y for y,a,b in matched if a and b] == study["both"]
    assert [y for y,a,b in matched if a and not b] == study["actual_only"]
    assert [y for y,a,b in matched if b and not a] == study["reversed_only"]
    assert [matched[-1][0], matched[0][0]+g+19] == study["shared_calendar"]
    after_launch = [r for r in cases if int(r["start"])>=1958]
    info[g] = dict(common_years=study["shared_calendar"],matched=len(matched),
                   actual_preserved=sum(a for _,a,b in matched),reverse_preserved=sum(b for _,a,b in matched),
                   first_full_year_after_index_launch=1958,post_launch_count=len(after_launch),
                   post_launch_paid=sum(r["full"]=="20" for r in after_launch),
                   post_launch_preserved=sum(int(r["capital_kept"]) for r in after_launch))
same_or_new("Sequence.csv",as_csv(series))
same_or_new("Sequence.json",dump(dict(scope="Post hoc order reversal and calendar overlap, Base Equity",
                                       critic=m.sha(m.HERE/"independent"/"OrderSensitivity.json"),data=info)))
print(info)
