"""Build from the sealed source tree. There is no application access in this builder."""
from pathlib import Path
from hashlib import sha256
import difflib,json,sys
HERE=Path(__file__).resolve().parent
E=HERE.parents[1]/'entry_clock'
H=E/'boundary3/scratch'
PARENT="0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae"
RUNNER="9f9e653d193e507b4a2f61d7fd34aa426d60e81f7e1bf0c64c698d8d0e4ca351"
def need(x):
    if not x:raise ValueError('unexpected path or checksum')
def sha(b):return sha256(b).hexdigest()
def data(f,h=None):
    need(f.resolve()==f and f.is_relative_to(E.parent) and f.is_file() and f.stat().st_size<6_000_000)
    b=f.read_bytes()
    if h:need(h==sha(b))
    return b
def save(f,b):
    need(f==f.resolve() and f.is_relative_to(HERE))
    f.parent.mkdir(exist_ok=True,parents=True)
    if not f.exists():
        with f.open('xb')as g:g.write(b)
    need(data(f)==b)
def encoded(v):return (json.dumps(v,indent=2,sort_keys=True)+'\n').encode()
def change(raw,before,after):
    need(raw.count(before)==1)
    return raw.replace(before,after)
def build():
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    manifest=json.loads(data(E/'Trial-3.json',PARENT))
    src={k:data(H/k,v)for k,v in manifest.items()}
    out=src.copy()
    inputs={f:data(HERE/f)for f in ['Plan.md','guard.inc','holders.inc','build.py','test_pool_binding.py']}
    guard='data/feeds.py'
    s=src[guard]
    first=s.index(b'    """Match the exact DEX pool.',s.index(b'def _pool(c:'))
    last=s.index(b'    lp = _map(market.get("lp"))',first)
    out[guard]=s[:first]+inputs['guard.inc']+s[last:]
    s=change(out[guard],b'def _pool(c: Candidate, markets):',b'def _pool(c: Candidate, markets, *, program=None):')
    s=change(s,b'    locked, vault = _pool(c, report.get("markets"))',
       b'    locked, vault = _pool(c, report.get("markets"), program=report.get("tokenProgram"))')
    s=change(s,b'def _audit(c: Candidate, report: dict, at: float)',inputs['holders.inc']+b'def _audit(c: Candidate, report: dict, at: float)')
    out[guard]=change(s,b'    top10, largest = _concentration(report.get("topHolders"), vault)',
       b'    # An unresolved pool cannot establish a comparable holder baseline.\n'
       b'    # Retain the timestamp, so later reviews see incomplete evidence.\n'
       b'    top10, largest = _holder_totals(c, report, locked, vault)')
    f='tests/test_feeds.py'
    s=change(src[f],b'from core.models import Candidate',b'from core.models import Candidate\nfrom live.tokens import USDC')
    s=change(s,b'for ch in "EFGHJKLMNPQR"',b'for ch in "E23456789FGH"')
    s=change(s,b'"mintA": MINT, "pubkey": POOL',b'"mintA": MINT, "mintB": USDC, "pubkey": POOL')
    s=change(s,b'pair(mint), pair(mint, liquidity=',b'pair(mint, quoteToken={"address": USDC}), pair(mint, liquidity=')
    out[f]=change(s,b'Candidate(MINT, "DEMO", 1.0, 1.0, pair=POOL)',b'Candidate(MINT, "DEMO", 1.0, 1.0, pair=POOL, quote_mint=USDC)')
    out[f]=change(out[f],b'        self.assertEqual(c.largest_pct, 20)',b'        self.assertIsNone(c.largest_pct)\n        self.assertIsNone(c.top10_pct)')
    f='tests/test_connected_paths.py'
    s=change(src[f],b'from live.tokens import USDC',b'from live.tokens import USDC\nfrom solders.token.associated import get_associated_token_address\nfrom solders.pubkey import Pubkey')
    out[f]=change(s,b'    market.update(mintA=MINT, pubkey=USDC_POOL)',
      b'    pool_key = Pubkey.from_string(USDC_POOL)\n'
      b'    base = str(get_associated_token_address(pool_key, Pubkey.from_string(MINT)))\n'
      b'    quote = str(get_associated_token_address(pool_key, Pubkey.from_string(USDC)))\n'
      b'    market.update(mintA=MINT, pubkey=USDC_POOL, liquidityA=base, liquidityB=quote)\n'
      b'    audit["topHolders"][0]["address"] = base')
    f='tests/test_large_report.py'
    s=src[f]
    at=s.index(b'        base = dict(mint=A, markets=')
    stop=s.index(b'        for duplicate',at)
    out[f]=s[:at]+change(s[at:stop],b'pair=PAIR, observed_at=1',b'pair=PAIR, observed_at=1, quote_mint=B')+s[stop:]
    new='tests/test_pool_binding.py'
    need(new not in src)
    out[new]=inputs['test_pool_binding.py']
    delta=[]
    for name,raw in out.items():
        if raw!=src.get(name):
            need(name in (guard,'tests/test_feeds.py','tests/test_large_report.py','tests/test_connected_paths.py',new))
            compile(raw,name,'exec')
            delta+=difflib.unified_diff(src.get(name,b'').decode().splitlines(True),raw.decode().splitlines(True),'a/'+name,'b/'+name)
        save(HERE/'scratch'/name,raw)
    save(HERE/'offline.py',data(H.parent/'offline.py',RUNNER))
    diff=''.join(delta).encode()
    save(HERE/'Changes.diff',diff)
    man=encoded({k:sha(v)for k,v in out.items()})
    save(HERE/'Trial.json',man)
    save(HERE/'Study.json',encoded(dict(source=PARENT,files=len(out),man=sha(man),runner=RUNNER,
        difference=sha(diff),inputs={k:sha(v)for k,v in inputs.items()})))
    print(len(out),sha(man),sha(out[guard]))
if __name__=='__main__':build()
