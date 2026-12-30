"""One named, strictly historical AAPL public API test. No requests on import."""
from datetime import UTC,datetime,timedelta
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
import json,re
from time import monotonic

ROOT=Path(__file__).resolve().parent
HOST="api.marketdata.app"
PATH="/v1/stocks/candles/15/AAPL/?from=1798577100&to=1798577999&extended=false&adjustsplits=false&adjustdividends=false"
START=1798577100
STEP=900
PIN="36af02326ddcd82a91a22a32f01ede5c0d9e8fdd08c6e95aaeead972347fb5b7"
CAP=65536
SCOPE=dict(symbol="AAPL",country="US",venue="XNAS",instrument_id="sec:cik:0000320193")


def utc():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def ts(epoch):
    return datetime.fromtimestamp(epoch,UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def enc(a):
    return (json.dumps(a,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")


def need(value,code):
    if not value:
        raise ValueError(code)


def pairs(fields):
    mapping=dict(fields)
    need(len(mapping)==len(fields),"duplicate_key")
    return mapping


def invalid(value):
    raise ValueError("non_finite")


def identity(inventory):
    rows=[r for r in inventory["rows"] if (r.get("country"),r.get("venue"),r.get("symbol"))==("US","XNAS","AAPL")]
    need(len(rows)==1 and rows[0].get("issuer_id")==SCOPE["instrument_id"] and
         rows[0].get("kind")=="common" and rows[0].get("name")=="Apple Inc. - Common Stock","identity")


def parse(raw,received):
    need(type(raw) is bytes and 0<len(raw)<=CAP,"size")
    data=json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_float=Decimal,parse_constant=invalid)
    need(type(data) is dict,"shape")
    need(data.get("s")=="ok","no_data" if data.get("s")=="no_data" else "service_error")
    need(set("ohlcvt")<=data.keys() and data.keys()<=set("sohlcvt")|{"symbol"},"fields")
    if "symbol" in data:
        need(data["symbol"] in ("AAPL",["AAPL"]),"symbol")
    for k in "ohlcvt":
        need(type(data[k]) is list and len(data[k])==1,"single_bar")
    t=data["t"][0]
    need(type(t) is int and t==START,"bar_time")
    need(type(data["v"][0]) is int and data["v"][0]>=0,"volume")
    prices=[data[k][0] for k in "ohlc"]
    need(all(type(v) in (int,Decimal) and 0<v<10**8 and Decimal(v).as_tuple().exponent>=-8 for v in prices),"decimal")
    opened,high,low,closed=prices
    need(low<=opened<=high and low<=closed<=high,"price_range")
    observed=datetime.fromisoformat(received)
    need(observed.tzinfo==UTC and observed.timestamp()>=t+STEP,"incomplete")
    return dict(**SCOPE,price=format(Decimal(closed),"f"),currency="USD",mode="historical_candle",
                candle_start_utc=ts(t),candle_end_utc=ts(t+STEP),received_utc=received,
                age_since_end_seconds=int(observed.timestamp())-t-STEP,quote_utc=None,
                identity_basis="response_and_path" if "symbol" in data else "single_symbol_request_path",
                current=False,delayed=False,eligible=False)


def once():
    plan=json.loads((ROOT/"HistoryPlan.json").read_bytes())
    need(plan["supplement"]==PIN==sha256((ROOT/"Historical.md").read_bytes()).hexdigest(),"plan")
    book=(ROOT.parents[1]/"world33/operator/Listings.json").read_bytes()
    need(sha256(book).hexdigest()==plan["inventory"],"inventory")
    identity(json.loads(book))
    dest=ROOT/"aapl"
    dest.mkdir()  # This path may be opened only once. No automatic retry.
    observed=dict(status="pending",url="https://"+HOST+PATH,started_utc=utc(),
                  calls=1,http=None,accepted=0,price_observations=0)
    need(plan["registered_utc"]<observed["started_utc"],"clock")
    with (dest/"opening.json").open("xb") as f:
        f.write(enc(observed))
    conn=HTTPSConnection(HOST,443,timeout=12)
    start=monotonic()
    try:
        conn.request("GET",PATH,headers={"User-Agent":"Pip-Research/1.0 (private noncommercial AAPL historical test)",
                                       "Accept":"application/json","Accept-Encoding":"identity",
                                       "Connection":"close"})
        with conn.getresponse() as resp:
            observed["http"]=resp.status
            need(resp.status in (200,203),"redirect" if 300<=resp.status<400 else "http_hold")
            need(resp.getheader("Content-Type","").split(";")[0].strip().lower()=="application/json","not_json")
            need(resp.getheader("Content-Encoding","identity")=="identity","encoding")
            raw=resp.read(CAP+1)
            observed.update(received_utc=utc(),bytes=len(raw),response_sha256=sha256(raw).hexdigest())
            need(monotonic()-start<=18 and observed["received_utc"]>=observed["started_utc"],"deadline")
            row=parse(raw,observed["received_utc"])
            local=enc(row)
            with (dest/"Private.json").open("xb") as f:
                f.write(local)
            observed.update(status="historical_only",price_observations=1,
                            private_sha256=sha256(local).hexdigest(),
                            candle_start_utc=row["candle_start_utc"],candle_end_utc=row["candle_end_utc"],
                            age_since_end_seconds=row["age_since_end_seconds"],identity_basis=row["identity_basis"])
    except ValueError as e:
        code=str(e)
        observed["status"]=code if code in {
            "size","duplicate_key","non_finite","shape","no_data","service_error","fields","symbol","single_bar",
            "bar_time","volume","decimal","price_range","incomplete","redirect","http_hold","not_json","encoding","deadline"
        } else "invalid_response"
    except Exception:
        observed["status"]="transport_hold"
    finally:
        conn.close()
        observed["finished_utc"]=utc()
        with (dest/"Receipt.json").open("xb") as f:
            f.write(enc(observed))
    return observed


if __name__=="__main__":
    print(json.dumps(once(),sort_keys=True))
