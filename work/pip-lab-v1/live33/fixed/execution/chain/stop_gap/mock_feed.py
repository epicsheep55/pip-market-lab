"""Synthetic Gecko/Kraken replies only. No client, external addresses or system clock."""
from datetime import UTC, datetime
from email.utils import formatdate
import json

import httpx

_GECKO = "https://api.geckoterminal.com/api/v2/networks/solana/"
_KRAKEN = "https://api.kraken.com/0/public/OHLC"


def _iso(stamp):
    return datetime.fromtimestamp(stamp, UTC).isoformat()


class Feed:
    """Use with a dispatcher that rejects every unmatched request."""
    def __init__(self, candidate, now):
        self.c = candidate
        self.at = int(now)
        self.calls = []

    def _listing(self, new):
        c = self.c
        age = c.age_minutes * 60
        if new and age >= 1800:
            return {"data": []}
        return {"data": [dict(type="pool", id="solana_" + c.pair,
            attributes=dict(pool_created_at=_iso(self.at - age)),
            relationships=dict(base_token=dict(data=dict(type="token", id="solana_" + c.mint)),
                               quote_token=dict(data=dict(type="token", id="solana_" + c.quote_mint))))]}

    def _tape(self):
        c = self.c
        rows = []
        # Five distinct, inert labels. One independent sale, followed by a newer buy.
        for i, age in enumerate((.25, 1, 2, 3, 4)):
            sale = i == 1
            src, dst = (c.mint, c.quote_mint) if sale else (c.quote_mint, c.mint)
            actor = "1" * 31 + "6789A"[i]
            assert actor not in (c.creator, c.mint, c.pair, c.quote_mint)
            attrs = dict(pool_address=c.pair, block_timestamp=_iso(self.at-age),
                         tx_hash="1" * 63 + "23456"[i], tx_from_address=actor,
                         kind="sell" if sale else "buy", from_token_address=src,
                         to_token_address=dst, volume_in_usd="1", from_token_amount="1",
                         to_token_amount="1", is_anomalous=False)
            rows.append(dict(type="trade", id=f"fixture-{i}", pool_address=c.pair, attributes=attrs))
        return {"data": rows}

    def _ohlc(self, pair):
        end = self.at - self.at % 300
        key, close = ("XXBTZUSD", "100.5") if pair == "XBTUSD" else ("SOLUSD", "101")
        bars = [[end - 300*i, "100", "102", "98", "100" if i else close, "100", "1", 1]
                for i in range(288, -1, -1)]
        return {"error": [], "result": {key: bars, "last": end}}

    def __call__(self, request):
        if request.method != "GET" or request.content:
            return None
        url = str(request.url)
        if url in (_GECKO + "trending_pools", _GECKO + "new_pools"):
            label = url.rsplit("/", 1)[-1]
            data = self._listing(label == "new_pools")
        elif url == _GECKO + "pools/" + self.c.pair + "/trades":
            label, data = "sales", self._tape()
        elif str(request.url.copy_with(query=None)) == _KRAKEN:
            params = request.url.params
            pair = params.get("pair")
            if (pair not in ("XBTUSD", "SOLUSD") or
                    sorted(params.multi_items()) != [("interval", "5"), ("pair", pair)]):
                return None
            label, data = pair, self._ohlc(pair)
        else:
            return None
        self.calls.append(label)
        body = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("ascii")
        headers = {"date": formatdate(self.at, usegmt=True), "age": "0",
                   "content-length": str(len(body)), "content-type": "application/json"}
        return httpx.Response(200, stream=httpx.ByteStream(body), headers=headers)
