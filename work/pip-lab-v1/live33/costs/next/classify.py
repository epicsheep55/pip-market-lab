"""Test a closed pair of fictional identity labels. No provider object is accepted."""
from pathlib import Path
from runpy import run_path

BASE = Path(__file__).resolve().parents[1]
assess = run_path(str(BASE/'watch.py'))['assess']
IDENTITY = dict(kind='candidate',asset='TOKEN',buy_out='TOKEN',sell_in='TOKEN',
                buy_in='USDC',sell_out='USDC',pool='P',buy_pool='P',sell_pool='P',
                usdc_decimals=6,planned=500000,entry=500000)
MEASURES = {'tokens','reverse','back','impact_pct','age_ms','span_ms','verified'}


def classify(packet,gas):
    """Only the invented TOKEN/P and a matched half-USDC plan are in test scope.

    In particular WSOL can be an intermediate yet cannot be the candidate.
    Matching tags simulate verified identity. They cannot prove a genuine market.
    """
    bound = (type(packet) is dict and packet.keys()==IDENTITY.keys()|MEASURES
             and all(type(k) is str for k in packet)
             and all(type(packet[k]) is type(v) and packet[k]==v for k,v in IDENTITY.items()))
    if not bound:
        return dict(assess(500000,gas,None),executable=False)
    pair = dict(entry_quote_raw=packet['entry'],tokens_quote_raw=packet['tokens'],
                reverse_input_raw=packet['reverse'],return_quote_raw=packet['back'],
                impact_pct=packet['impact_pct'])
    case = assess(packet['planned'],gas,pair,verified=packet['verified'],
                  age_ms=packet['age_ms'],span_ms=packet['span_ms'])
    return dict(case,executable=False)


def illustration(back=499842,*,reference=False):
    """The 42 token units and the clock are invented in both fixture packets."""
    case = dict(IDENTITY,tokens=42,reverse=42,back=back,impact_pct='0.25',
                age_ms=1000,span_ms=1000,verified=True)
    if reference:
        case.update(kind='reference',asset='WSOL',buy_out='WSOL',sell_in='WSOL')
    return case
