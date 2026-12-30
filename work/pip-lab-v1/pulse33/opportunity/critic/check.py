"""Purely synthetic LUMI inputs. No collection, accounts, file writes or network."""
from collections import Counter
from datetime import datetime
from decimal import Decimal, localcontext
import json
from pathlib import Path
from runpy import run_path

ADAPTER = Path(__file__).resolve().parents[1] / "adapter.py"
ROW = dict(source="tase_data_hub", country="IL", venue="XTAE", symbol="LUMI",
           figi="BBG000BXB0V7", security_number="604611", kind="ordinary_share",
           currency="ILS", unit="agorot", price="1234.5", basis="official_unadjusted_close",
           session_date="2026-12-30", published_utc="2026-12-30T15:45:00Z",
           retrieved_utc="2026-12-30T16:10:00Z")
NOW = "2026-12-30T16:20:00Z"
LATEST, OLD = "latest_scheduled_close", "historical_close"


def probe(reader):
    checked = Counter()
    failures = []

    def trial(label, row, now=NOW, *, state=None, price="12.345", **options):
        before = row.copy()
        try:
            result = reader(row,as_of_utc=now,**options)
        except ValueError:
            if state is None:
                checked["rejected"] += 1
            else:
                failures.append((label,"rejected valid"))
        except Exception as exc:
            failures.append((label,type(exc).__name__))
        else:
            if state is None:
                failures.append((label,"accepted invalid"))
            elif (type(result) is not dict or result.get("state")!=state or
                  result.get("realtime") is not False or type(result.get("price_ils")) is not str or
                  Decimal(result["price_ils"]) != Decimal(price)):
                failures.append((label,"incorrect classification, price or realtime flag"))
            else:
                # Separate publication, observation and session clocks. No delay is known.
                end = row["session_date"] + ("T11:50:00Z" if row["session_date"]=="2027-01-01" else "T15:30:00Z")
                elapsed = lambda t: int((datetime.fromisoformat(now)-datetime.fromisoformat(t)).total_seconds())
                assert result["session_date"]==row["session_date"] and result["scheduled_end_utc"]==end
                assert (result["latest_scheduled_day"]==row["session_date"]) == (state==LATEST)
                assert result["seconds_since_scheduled_end"] == elapsed(end)
                assert result["seconds_since_publication"] == elapsed(row["published_utc"])
                assert result["seconds_since_receipt"] == elapsed(row["retrieved_utc"])
                assert result["feed_delay_seconds"] is None and result["tradable"] is False
                assert result["source_verified"] is False and result["research_only"] is True
                assert type(result["orders"]) is int and result["orders"]==0
                checked[state] += 1
        if row != before:
            failures.append((label,"input mutated"))

    def accept(label, row, now=NOW, state=LATEST, price="12.345"):
        trial(label,row,now,state=state,price=price,permitted=True)

    def reject(label, changes, now=NOW):
        trial(label,ROW|changes,now,permitted=True)

    accept("fractional agorot",ROW.copy())
    accept("already major",ROW|dict(unit="ILS",price="12.345"))
    accept("no magnitude inference",ROW|dict(unit="ILS"),price="1234.5")
    accept("sub-agora",ROW|dict(price="0.25"),price="0.0025")
    accept("precision boundary",ROW|dict(price="9999999999999999.123456789012"),
           price="99999999999999.99123456789012")
    reject("fraction too long",dict(price="1.1234567890123"))
    reject("integer too long",dict(price="12345678901234567"))
    # Identity and exact permitted scope must be present on every individual row.
    trial("default permission",ROW.copy())
    for i,value in enumerate((False,None,1,"True","yes")):
        trial(f"permission {i}",ROW.copy(),permitted=value)
    for field in ROW:
        trial("missing "+field,{k:v for k,v in ROW.items() if k!=field},permitted=True)
        reject("type "+field,{field:True})
    reject("additional field",dict(delay="0"))
    for key, values in {
        "source":("issuer","tase_data_hub "),
        "country":("US","il"), "venue":("XNAS","TASE"), "symbol":("lumi","POLI"),
        "figi":("BBG000BXB0P4","BBG001S79ZS4","BBG000F23M06"),
        "security_number":("604612","0604611","604611 ",604611),
        "kind":("index","adr","open_fund"), "unit":("","USD","major","ILS "),
        "currency":("USD","ILA",""), "price":("0","0.0","-1","NaN","Infinity","1e3","1,234.5",
                                            "12.34\n","1234.5 ","+1","",None,1234.5),
        "basis":("adjusted_close","delayed_last","repurchase_average","index","holding","realtime"),
        "session_date":("2026-12-31","2026-12-27","2026-12-26","2026-10-27",
                        "2026-02-29","20261230","2026-12-30T00:00:00Z",""),
        "published_utc":("2026-12-30T15:29:59Z","2026-12-30T16:10:01Z","2026-12-30T15:45:00",""),
        "retrieved_utc":("2026-12-30T15:44:59Z","2026-12-30T16:20:01Z","2026-12-30",""),
    }.items():
        for i,value in enumerate(values):
            reject(f"{key} variant {i}",{key:value})
    reject("as of before receipt",{},"2026-12-30T16:09:59Z")
    reject("as of unzoned",{},"2026-12-30T16:20:00")
    accept("previous day published late",ROW|dict(session_date="2026-12-29"),state=OLD)
    accept("previous day received late",ROW|dict(session_date="2026-12-29",
           published_utc="2026-12-29T15:45:00Z"),state=OLD)
    accept("same close before next scheduled end",ROW.copy(),"2026-12-31T15:29:59Z")
    accept("same close after next scheduled end",ROW.copy(),"2026-12-31T15:30:01Z",OLD)
    dec31 = ROW|dict(session_date="2026-12-31",published_utc="2026-12-31T15:45:00Z",
                     retrieved_utc="2027-01-01T00:01:00Z")
    accept("Friday before end",dec31,"2027-01-01T11:49:59Z")
    accept("Friday exactly at end",dec31,"2027-01-01T11:50:00Z",OLD)
    accept("Friday after end",dec31,"2027-01-01T11:50:01Z",OLD)
    sunday = "2027-01-03T13:00:00Z"
    fri = ROW|dict(session_date="2027-01-01",published_utc="2027-01-01T11:51:00Z",
                   retrieved_utc="2027-01-03T11:00:00Z")
    accept("Friday retrieved Sunday",fri,sunday)
    accept("next regular session over",fri,"2027-01-04T15:31:00Z",OLD)
    reject("Friday premature",fri|dict(published_utc="2027-01-01T11:49:59Z"),sunday)
    reject("Sunday settlement",dict(session_date="2027-01-03",published_utc="2027-01-03T15:45:00Z",
           retrieved_utc="2027-01-03T16:01:00Z"),"2027-01-03T16:11:00Z")
    # No arithmetic should silently round the scale merely because the caller's
    # decimal context is small.
    with localcontext() as ctx:
        ctx.prec = 4
        accept("caller precision",ROW.copy())
    return dict(checked),failures


def export_probes(module):
    reader = module["read_export"]
    columns = dict(security_number="security",session_date="day",price="close")
    context = {k:v for k,v in ROW.items() if k not in columns}
    payload = b"day,close,security\r\n2026-12-30,1234.5,604611\r\n"
    args = dict(as_of_utc=NOW,columns=columns,context=context,permitted=True)
    direct = module["read_close"](ROW,as_of_utc=NOW,permitted=True)
    from_file = reader(payload,**args)
    assert from_file == direct == reader(b"\xef\xbb\xbf"+payload,**args)
    # Identical unlabelled bytes cannot authenticate the operator-supplied unit.
    other = reader(payload,**(args|dict(context=context|dict(unit="ILS"))))
    assert Decimal(other["price_ils"]) == 100*Decimal(from_file["price_ils"])
    assert other["source_verified"] is False and other["tradable"] is False
    invalid = [
        (payload,dict(permitted=False)), (payload,dict(permitted=1)), (None,{}), (b"",{}),
        (b"x"*8193,{}), (payload.decode(),{}), (b"\xff"+payload,{}),
        (payload.replace(b"security",b"close"),{}),
        (payload.replace(b"604611",b"604612"),{}), (payload.replace(b"close",b"last"),{}),
        (payload.replace(b"1234.5",b"1234,5"),{}),
        (payload.replace(b"2026-12-30",b"2026-12-31"),{}),
        (payload + payload.splitlines()[1]+b"\n",{}), (payload.splitlines()[0],{}),
        (payload,dict(columns=columns|dict(price="day"))),
        (payload,dict(context=context|dict(price="1234.5"))),
        (payload,dict(context={k:v for k,v in context.items() if k!="unit"})),
        (payload,dict(context=context|dict(source="unverified"))),
    ]
    for key in columns:
        # Even when syntactically complete, the operator cannot supply quote,
        # session or security number solely through static context.
        smaller = {k:v for k,v in columns.items() if k!=key}
        data = (",".join(smaller.values())+"\n"+",".join(ROW[k] for k in smaller)+"\n").encode()
        invalid.append((data,dict(columns=smaller,context=context|{key:ROW[key]})))
    for i,(data,overrides) in enumerate(invalid):
        try:
            reader(data,**(args|overrides))
        except ValueError:
            continue
        raise AssertionError(("invalid export accepted",i))
    return dict(export_accepted=3,export_rejected=len(invalid))


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    module = run_path(str(ADAPTER))
    checked, failures = probe(module["read_close"])
    if failures:
        raise AssertionError(failures)
    checked.update(export_probes(module))
    return dict(**checked,synthetic=sum(checked.values()),observations=0)


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True))
