"""Replay the original and corrected affected account and isolate every recorded change."""
from copy import deepcopy
from decimal import localcontext
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent


def check():
    checked=[]
    for folder,pin in ((HERE/"first","633839938765e94e38df96c28e72ee745085892651d56c50215fa3f958b010a7"),
                       (HERE,"b205cfd98b6709edf50c44d517828c8541013b929464d47eff94010415a0e403")):
        code=folder/"check.py"
        data=(folder/"Check.json").read_bytes()
        receipt=json.loads((folder/"Frozen.json").read_bytes())
        assert sha256(data).hexdigest()==pin
        assert sha256(code.read_bytes()).hexdigest()==receipt["code"]
        raw=(HERE.parents[2]/"multi_asset/Adjusted.csv").read_bytes()
        assert sha256(raw).hexdigest()==receipt["archive"]
        api=run_path(str(code))
        expected=json.loads(data)
        with localcontext() as context:
            context.prec=72
            choices,groups=api["make_signals"](api["read_panel"](raw))
            assert choices==expected["decisions"]
            affected=api["ledger"](8,"fractional","equal","full",choices,groups)
            assert expected["cases"].count(affected)==1
        checked.append(expected)
    original,corrected=checked
    patched=deepcopy(original)
    target=next(c for c in patched["cases"] if c["capital"]==8 and c["rule"]=="equal" and
                c["cost"]=="fractional" and c["period"]=="full")
    assert target["buys"]==50
    changes={"2020-02":1,"2020-03":1,"2025-10":2}
    for record in target["monthly"]:
        if record["month"] in changes:
            assert record["buys"]==changes[record["month"]] and record["turnover"]=="0.000000000000"
            target["buys"]-=record["buys"]
            record["buys"]=0
    assert target["buys"]==46 and patched==corrected
    return dict(original=50,corrected=46,removed_by_month=changes,
                all_other_fields_unchanged=True)
