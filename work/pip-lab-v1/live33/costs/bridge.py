"""Cross-check only. Parser output is never a market receipt."""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent/'execution/Pair.json'
PIN = '761607a7db0b0d06b1eec72a24ced0b36bff0958a802e07950c72d7c0b6cf1c9'
FIELDS = ('entry_quote_raw','tokens_quote_raw','reverse_input_raw','return_quote_raw','impact_pct')


def exercise(assess):
    body = SOURCE.read_bytes()
    assert sha256(body).hexdigest()==PIN
    src = json.loads(body)
    assert src['synthetic'] is True and src['live_authority'] is False and src['verified_trades']==0
    terms = {k:src[k] for k in FIELDS}
    assert terms['entry_quote_raw']==500000 and terms['tokens_quote_raw']==terms['reverse_input_raw']
    invented = dict(zip(FIELDS,(500000,42,42,515000,'0.5'),strict=True))
    cases = []
    for scenario,origin,pair,assumed,gas in (
        ('parser_only','execution',terms,False,20000),
        ('illustrative_calm','execution',terms,True,20000),
        ('illustrative_other','execution',terms,True,30000),
        ('invented_boundary','invented',invented,True,20000)):
        ms = 1000 if assumed else None
        result = assess(500000,gas,pair,verified=assumed,age_ms=ms,span_ms=ms)
        cases.append(dict(scenario=scenario,origin=origin,assume_verified=assumed,age_ms=ms,
                          span_ms=ms,gas=gas,pair=pair,result=result))
        assert result['verified_trades']==0 and result['live_authority'] is False
    assert [c['result']['verdict'] for c in cases]==['unavailable','fails_95','fails_95','meets_95']
    assert [c['result']['shortfall_micro'] for c in cases]==[None,28626,48626,0]
    return src,dict(source_sha256=PIN,synthetic=True,verified_trades=0,live_authority=False,cases=cases)
