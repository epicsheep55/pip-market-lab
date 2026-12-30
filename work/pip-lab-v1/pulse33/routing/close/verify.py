"""Local only. Reconcile reported levels and timestamps, not article text."""
from datetime import datetime
from decimal import Decimal as D
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent


def check():
    if not __debug__:
        raise RuntimeError("Enable checks")
    docs={}
    end=datetime.fromisoformat("2026-12-30T21:00:00Z")
    for file,code in (("TopNews",200),("USNews",200),("TopSecond",200),("YahooFinance",200),
                      ("AP",403),("MarketWatch",401),("ReutersUpdate",403)):
        r=json.loads((HERE/(file+".json")).read_bytes())
        assert r["http_status"]==code
        assert end<datetime.fromisoformat(r["started_utc"])<=datetime.fromisoformat(r["seen_utc"])
        docs[file]=r
    assert docs["TopNews"]["sha256"]==docs["TopSecond"]["sha256"]
    assert docs["YahooFinance"]["sha256"]=="785136c56f64393f56a9bf977c07b24d5a43435cc416cdd9c9e521ae978a2228"
    assert end<datetime.fromisoformat("2026-12-30T21:03:50Z")<datetime.fromisoformat(docs["YahooFinance"]["seen_utc"])
    figures=(("Dow","50455.94","49974.84","481.10"),("SP500","7393.40","7331.52","62.65"),
             ("NasdaqComposite","24936.33","24727.47","208.86"))
    rows={}
    for name,prior,level,reported_loss in figures:
        change=D(level)-D(prior)
        rows[name]=dict(points=str(change), percent=str((100*change/D(prior)).quantize(D(".01"))),
                        mismatch_points=str(abs(change+D(reported_loss))))
    assert [row["mismatch_points"] for row in rows.values()]==["0.00","0.77","0.00"]
    return rows


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
