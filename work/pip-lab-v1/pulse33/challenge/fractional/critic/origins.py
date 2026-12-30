"""Dated source checks and an exact counterexample, with no imported model."""
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json

LAB = Path(__file__).resolve().parents[4]
EVIDENCE = {
    "multi_asset/Portfolio.md": (
        "0401acd757b6bacdb3397cc9e33265fca47e966339f667abc42aac55be3bf1ec",
        "A scaled ticket below $25 still pays the stated fee."),
    "multi_asset/engine.py": (
        "f92413d5d76b3f4b6b268084205d26b839133f5d0813bf83be8d8d3af83d105f",
        "if want>EPS and excess<25:continue", "if v>=25]", "scale=min(1.,cap/", "spend=gross*scale"),
    "multi_asset/Interface.md": (
        "b3a2653bdf90b7fa8159faf64d884bab6c6a72f0644186525ef7bab838bd2548",
        "broad fund its full investment budget", "10% per direct holding"),
    "teams/ai_growth/Plan.md": (
        "4a56296e423d5882b5bde53b95e9a5e4bd82dc99a08894304a0f28f50396e732",
        "A 10% target does not bound"),
    "teams/invest_infra/alpaca/Evidence.md": (
        "75ff3ae2c7eeaceb95184e2a7d52292910e9f5ab71c192f3de4fdd6ba77fe117",
        "Live stock access remains unverified.", "Buy entry minimum", "is $1.", "Round each daily total up"),
    "teams/invest_infra/ibkr/Evidence.md": (
        "ed2f332afa238494a7e559ad2f5b84978b5a63f9bffeb3fa021470b985086a90",
        "excludes Israeli residents across account types", "TWS API restrictions"),
    "teams/invest_infra/README.md": (
        "30ea8aec799d24c6309d28a63dbee9f202c7ae91996600edde4b881003a4d3f8",
        "62¢ order and the 80¢ ceiling"),
    "teams/research/Decision.md": (
        "46c6152b50884af59a5611cd728121983d1d05f2f2c7b696351c31ab9eee31c4",
        "10% ceiling on $8", "Blink describes fractional ETFs", "general orders from $1",
        "deposits require shekels"),
    "pulse33/ideas/Plan.md": (
        "43cd9189fb2c0ba5bec0b2cc3b6638ca2e14eaa13f70939eb2644caeaa931406",
        "Buy increases of at least $25", "$0.25 minimum rebalancing difference"),
    "pulse33/costs/Plan.md": (
        "618052456da684af2fad584829c3461fda0de58eb113fcc110029fc928152101",
        "$25 entry minimum", "No purchase if the gross minimum and its fee do not fit."),
}


def verify():
    for filename, (pin, *phrases) in EVIDENCE.items():
        data = (LAB/filename).read_bytes()
        if sha256(data).hexdigest() != pin:
            raise ValueError(filename)
        text = data.decode("utf-8-sig")
        cursor = 0
        for phrase in phrases:
            cursor = text.index(phrase, cursor) + len(phrase)
    request = cash = F(25)
    fixed, rate = F(1), F(5,10000)
    fill = request * min(1, (cash-fixed)/(request*(1+rate))) if request >= 25 else F(0)
    if not (0 < fill < 25 and fill*(1+rate)+fixed == cash):
        raise ValueError("scaled purchase")
    if not (F(62,100) < 8*F(1,10) < 1):
        raise ValueError("pilot economics")
    return {"pinned_local_sources":len(EVIDENCE), "request_usd":25, "scaled_gross_usd_exact":str(fill),
            "entry_cents":100, "pilot_cap_cents":80, "regional_eligibility":"unverified",
            "orders":0,"research_only":True}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
