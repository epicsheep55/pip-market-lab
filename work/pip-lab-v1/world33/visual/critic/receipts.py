"""Read five supplied public metadata files only. Never import a collector."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json

WORLD=Path(__file__).resolve().parents[2]
PINS={
    "dataset/first":"02262e9fd2b79f35ee3f35948a0ed4a531733a353d5e1dc9c949b3224cac90c9",
    "opportunity/first":"076c736d27bb546454063e4b318f5c7665d61f8a014720ec0c0d69ad951a6434",
    "execution/first":"580cd423f9afce993f860644c82586fa9beb53872660d040ef8efe783640164d",
    "dataset/history":"a066827d2997027091048af278243cc4d471352adccc3b29c7de5575b06cdf58",
    "sector":"8c9357d07dfeea1949d0ea765b31fbf4e695dac47858f9c3f6086608c455184f",
}


def sources():
    if not __debug__:
        raise ValueError("use Python without -O")
    src={}
    for sub,pin in PINS.items():
        b=(WORLD/sub/"source.json").read_bytes()
        if sha256(b).hexdigest()!=pin:
            raise ValueError("unreviewed receipt "+sub)
        record=json.loads(b)
        src[record["source"]]=record
    us,il,tw,h=(src[k] for k in ("us_directory","openfigi_xtae","twse","sec_ftd"))
    assert us["rows"]==sum(us["counts"]["provider"].values())==8852
    assert il["rows"]==il["observed_records"]-il["excluded"]["ambiguous_hierarchy"]==537
    assert tw["rows"]==sum(tw["counts"]["kinds"].values())==1406
    assert tw["counts"]["supported_closes"]==sum(tw["counts"]["closes_by_kind"].values())==1368
    assert h["inventory_rows"]==us["rows"] and h["price_rows"]==sum(h["price_dates"].values())==3517
    assert h["rows"]==h["price_rows"]+h["prior_status"]["current_missing"]==3531
    sales=src["sec_fsds_2026q3"]
    assert "unscaled nominal USD for four quarters ending 2026-06-30" in sales["units"]
    assert sales["sales"]["common_listings"]==us["counts"]["kind"]["common"]==3170
    return src


def reconcile(page):
    """Check known observed sources separately from future independent additions."""
    data=page.snapshot
    assert data["mode"]=="observed"
    src=sources()
    index={r["source"]:r for r in data["sources"]}
    audit={}
    for key in src.keys()&index.keys():
        receipt=src[key]
        assert index[key]["status"]==receipt["status"]
        rows=[r for r in data["rows"] if r["source"]==key]
        if key=="sec_fsds_2026q3":
            assert not rows,"filings do not create another inventory"
            sales=receipt["sales"]
            base=[r for r in data["rows"] if r["source"]=="us_directory" and r["kind"]=="common"]
            comparable=[r for r in data["rows"] if r.get("revenue_usd") is not None]
            assert len(base)==sales["common_listings"]
            assert all(r["revenue_source"]==key and r["country"]=="US" and r["kind"]=="common" and
                       r["revenue_period"]=="2026-06-30" and r["issuer_id"] and r["source"]=="us_directory"
                       for r in comparable)
            assert len(comparable)==sales["comparable_common_listings"]==62
            per_issuer={}
            for r in comparable:
                revenue=Decimal(r["revenue_usd"])
                assert revenue>0 and per_issuer.setdefault(r["issuer_id"],revenue)==revenue
            assert len(per_issuer)==sales["comparable_issuers"]==61
            low=[r["issuer_id"] for r in comparable if Decimal(r["revenue_usd"])<100000000]
            assert len(low)==sales["below_100m_common_listings"]==23
            assert len(set(low))==sales["below_100m_issuers"]==23
            assert "sales" in page.ids and all(hint in page.js for hint in
                       ("issuer revenue","June 30, 2026","do not measure market value","Sales unknown"))
            audit[key]=len(comparable)
            continue
        if key=="sec_ftd":
            assert not rows,"archive rows must not create a second inventory"
            prices=[r for r in data["rows"] if r.get("price_source")==key and r["price"]]
            assert all(r["source"]=="us_directory" and r["currency"]=="USD" and r["group"]=="other"
                       and r["price_kind"]=="reference" and r["volume"] is None for r in prices)
            assert Counter(r["asof"] for r in prices)==receipt["price_dates"]
            audit[key]=len(prices)
            continue
        assert len(rows)==receipt["rows"]
        audit[key]=len(rows)
        if key in ("us_directory","openfigi_xtae"):
            assert all(r.get("price_source") or not r["price"] for r in rows)
        if key=="openfigi_xtae":
            assert all(r["country"]=="IL" and not r["price"] and r["volume"] is None for r in rows)
        if key=="twse":
            assert all(r["price"] is None or (r["price_kind"]=="close" and r["currency"]=="TWD"
                       and r["asof"]==receipt["asof"]) for r in rows)
            assert sum(r["price"] is not None for r in rows)==receipt["counts"]["supported_closes"]
            assert sum(r["volume"] is None for r in rows)==receipt["counts"]["missing_volume"]
            assert receipt["terms"] in index[key]["terms"]
            assert receipt["terms"] in "".join(page.text),"full attribution unavailable without script"
    if "openfigi_regions" in index:
        inventory=[r for r in data["rows"] if r["source"]=="openfigi_regions"]
        assert len(inventory)==index["openfigi_regions"]["rows"]
        assert all(r["group"]=="unpriced" and r["volume"] is None for r in inventory)
        assert all(label in page.js for label in ("RADA","AXU","Trading status unconfirmed","OpenFIGI identifiers may be inactive"))
        flags=[r for r in data["rows"] if r.get("timing")=="Historical identifier · inactive evidence"]
        assert sorted((r["symbol"],r["source"]) for r in flags)==[("AXU","openfigi_regions"),("RADA","openfigi_xtae")]
        assert "Evidence of inactivity. No current trading status confirmed." in page.js
        audit["openfigi_regions"]=len(inventory)
    return audit


if __name__=="__main__":
    print({k:v["rows"] for k,v in sources().items()})
