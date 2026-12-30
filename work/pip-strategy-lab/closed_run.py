"""Manual post-cutover reports for the closed roster. No polling, enrollment or swaps.

The old study compares its sources to the installed app. That app has now
changed. Only in this analysis process, compare the archived code against a
separate copy of the actual installation at enrollment. The original checks
still run, and price-provider quiet checks read the CURRENT scanner.
"""
from __future__ import annotations
import sys, runpy
from records import ROOT, STAGED, LIVE, load
from freeze import checksum, verify

BASE="8b25dd96e099e16c3840da15d10450e51571347fccca3066fd3ef10772b39391"
SOURCES=("core/models.py","core/limits.py","agents/common.py","agents/registry.py",
         "agents/risk.py","agents/trade.py","agents/proof.py","agents/market.py",
         "data/entry_quotes.py","live/admission.py","live/tokens.py","core/outcomes.py")
SEALED={
 "forward":"41f1d15357491c3f7265fb4e00239eb2e1aa54fa8897520600afe4b3238dd609",
 "deferred":"96a84b8544079b6fbc4bcc2fb704c4a46132e53278e672214352451a69e1ef2d",
 "reference":"2c930717da436599d369d36919c5a8092404f0cff5edfb060deacb9e60c13f18",
 "smaller":"3759a686a6cc6b1754a0671b13365b1eb3168d02fa01245022f3bfeed83a2d9e",
 "eight":"9db342534f57ac23b81b1f76ce849de23b70264f0908cde7c941fd77dc0df8a1",
 "continuity":"d52f7632f179c6409be0b8715fc72fe89bbf16539d99cb4b70b564cdbb962173",
}
REPORTS={"release.py","render.py","hourly_study.py","forecast_check.py",
         "pattern_check.py","combined_prices.py"}

def require(ok,msg):
    if not ok:raise ValueError(msg)

def verify_archive():
    verify()
    where=ROOT/"baseline-source"
    base=ROOT.parent/"pip-strength-base.json"
    require(base.resolve()==base and checksum(base)==BASE,"Pre-install source list changed")
    original=load(base)
    for key in SOURCES:
        p=where/key
        require(p.resolve()==p and checksum(p)==original[key]==checksum(STAGED/key),
                "Closed study source does not match installation "+key)
    require(not (where/'runtime').exists(),"The source snapshot must have no operational state")
    for name,summed in SEALED.items():
        p=ROOT/(name+".jsonl")
        require(p.resolve()==p and checksum(p)==summed,"Closed study changed "+name)
    return where

def archived_reporting():
    where=verify_archive()
    import deferred_lab,cost_screen,archives,records,forward,quote_only
    # The baseline path has no status.json or signals.json, so a sampler using
    # either of these two modules would fail closed. No sampler is started.
    deferred_lab.LIVE=cost_screen.LIVE=where/"runtime"/"mainnet"
    require(records.LIVE==archives.LIVE==forward.LIVE==LIVE and LIVE.parents[1].name=="crypto_consensus",
            "Quiet checks must still use the active app")
    deferred_lab.checked_modules()
    cost_screen.validate()
    require(checksum(ROOT/"closed-costs.json")=="e99e837d2f196b41e8b3993c985aff66b0089f0882e4378662664a037a27cec0",
            "Sealed cost screen mismatch")

if __name__=="__main__":
    require(len(sys.argv)>1 and sys.argv[1] in REPORTS,"Unknown report")
    target=ROOT/sys.argv[1]
    require(target.resolve()==target,"Unexpected report location")
    archived_reporting()
    sys.argv=sys.argv[1:]
    runpy.run_path(str(target),run_name="__main__")
