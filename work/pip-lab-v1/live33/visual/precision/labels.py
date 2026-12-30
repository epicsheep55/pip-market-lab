"""Exercise the canonical quote formatter and public projection on synthetic data."""
from dataclasses import field
from pathlib import Path
import json
import runpy
import subprocess

ROOT = Path(__file__).resolve().parent
base = runpy.run_path(str(ROOT / "producer.py"))
g = base["load"]()
g["field"] = field
read = base["read_functions"]
read("core/models.py", "Candidate Plan MAX_AGE MAX_SLIPPAGE_PCT GAS_USD SWAP_FEE_PCT", g)
read("agents/common.py", "number fresh", g)
read("agents/proof.py", "count quote_problem migration_problem dev_complete social_complete volume_complete", g)
read("core/evidence_status.py", "describe", g)
now = base["NOW"]


def result(raw, impact=.25, entry=500_000):
    c = g["Candidate"]("test", "synthetic", 1, now-12, pair="pool", quote_pool="pool",
                       quote_mint_in_scope="test", quote_full=True, quote_status="verified",
                       quote_at=now-20, exit_quote_at=now-15, entry_quote_raw=entry,
                       return_quote_raw=raw, tokens_quote_raw=10, impact_pct=impact,
                       x_status="synthetic", tg_status="synthetic")
    data = g["describe"](c, g["Plan"](entry / 1e6, 1), now-12)
    assert data["quote_coverage"] and data["quote_status"] == "Two-way quote checked"
    row = dict(quote_status=data["quote_status"], quote_coverage=True, quote_check=data["quote_check"],
               source="live", roster=g["MARKET"], cycle=5, at=now-12, votes=[], vetoes=[],
               quote_at=c.quote_at, exit_quote_at=c.exit_quote_at)
    sample = dict(mode="live", paper=False, cycle=5, at=now-10, roster=g["MARKET"],
                  portfolio={}, risk_outage=False, scans=[row], sources={})
    sample["quote_monitor"] = g["summarize_quotes"](sample)
    public = g["_status"](sample)
    assert public["quote_monitor"]["complete"] == 1
    projected = public["scans"][0]
    assert projected["quote_coverage"] is True
    assert projected.get("quote_check") in (None,data["quote_check"])
    status = {k:public[k] for k in ("quote_monitor","cycle","at","risk_outage")}
    view = {k:projected[k] for k in ("quote_coverage","quote_status","quote_check") if k in projected}
    return data["quote_check"], [status, [view], True, now]


checks = {
    "ordinary": (480_000,),
    "cap": (480_000,1.0),
    "over_cap": (480_000,1.00001),
    "tiny_return": (1,),
    "tiny_display_only": (1,0,1),
    "large": (10**17,),
    "last_visible": (10**18-65,),
    "first_suppressed": (10**18-64,),
    "trillion": (10**18,),
    "uint64_max": (2**64-1,),
}
values = {name:result(*args) for name,args in checks.items()}
js = r"""
const fs=require('node:fs'),vm=require('node:vm');
const helper=fs.readFileSync(process.argv[1],'utf8');
const ctx=vm.createContext({payload:fs.readFileSync(0,'utf8')},{codeGeneration:{strings:false,wasm:false}});
const code=helper+'\nJSON.stringify(JSON.parse(payload).map(a=>quoteReviewInfo(...a)))';
process.stdout.write(vm.runInContext(code,ctx,{timeout:3000}));
"""
tested = subprocess.run(["node","-e",js,str(ROOT.parent/"quote.js")],
    input=json.dumps([args for label,args in values.values()]),capture_output=True,text=True,
    encoding="utf-8",timeout=12,check=True)
outputs = json.loads(tested.stdout)
assert len(outputs) == len(checks)
for (name,(label,args)),out in zip(values.items(),outputs):
    shown = "quote_check" in args[1][0]
    assert shown == (checks[name][0] < 10**18-64), name
    assert out["count"] == 1
    assert ("Latest pair expiry still ahead." in out["note"]) == (shown and name!="over_cap"),name
    assert ("Price impact over 1%." in out["note"]) == (name=="over_cap")
    print(name, "intact" if shown else "suppressed", out["label"])
