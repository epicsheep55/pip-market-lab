"""Download a fixed, small basket of public Binance USDC monthly files. No account clients."""
from datetime import datetime
from pathlib import Path
import spot
import httpx,time,sys,json
import native as n
COINS=tuple(x['token']for x in n.read('universe.json'))
def import_one(sym,month,client):
    # Reuse the same strictly checked .zip format with a separate symbol allowlist.
    spot.ok(sym in COINS and sym.isalpha() and len(sym)<=8,'unsupported proxy')
    original=spot.SPOT
    try:
        spot.SPOT=(sym+'USDC',)
        return spot.spool(sym+'USDC',month,client)
    finally:
        spot.SPOT=original
def basket(first,last,coins=COINS):
    n.ok(first in ('2024-11','2025-01','2026-01','2026-06')and last in ('2025-12','2026-05','2026-11'),'period')
    if first.startswith('2026'):
        from rotate import verify
        verify()
    with httpx.Client(trust_env=False,timeout=14,follow_redirects=False) as client:
        for sym in coins:
            for s in spot.months(first,last):
                try:
                    q=import_one(sym,s,client)
                    print(sym,s,len(q),flush=True)
                except httpx.HTTPStatusError as e:
                    print('public archive status',sym,s,e.response.status_code,flush=True)
                    if e.response.status_code!=404:raise SystemExit(2)
                except httpx.HTTPError as e:
                    print('unavailable',sym,s,type(e).__name__,flush=True)
                    raise SystemExit(3)
if __name__=='__main__':basket(*sys.argv[1:3],tuple(sys.argv[3:])or COINS)
