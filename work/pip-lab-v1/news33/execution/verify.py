"""One pass over local evidence. No source, feed or clock requests."""
from datetime import datetime, date
from hashlib import sha256
from pathlib import Path
import json
import runpy
import re

P = Path(__file__).resolve().parent


def read(name, pin=None):
    raw = (P/name).read_bytes()
    if pin:
        assert sha256(raw).hexdigest() == pin, name
    return json.loads(raw)


def check():
    if not __debug__:
        raise ValueError("Assertions required")
    associated = read("Associations.json", "64f7a61313c061d10c7af5358f10fed5b7e95623622c77cded3ac885a08d8f8f")
    items = read("Events.json", "f8af90f5e1bf1a45706b96b776bf51ddaa38492e5618ea577de5a43911069089")
    source = read("Receipt.json", associated["receipt_sha256"])
    d = read("../../world33/operator/Listings.json", associated["directory_sha256"])
    scope = read("Coverage.json")
    assert sha256((P/"observe.ps1").read_bytes()).hexdigest() == "15b26f04d69ccf78dd6de04af24c90ccc2556cbaa0f8bc15a114cac5a688b4ad"
    assert source["status"] == "read" and source["http_status"] == 200
    assert source['sha256'] == associated['source_sha256'] and source["bytes"] == 54945
    assert source["requests"] == 1 and not source['retained_raw'] and source['redirects'] == 0
    assert source['url'] == associated['source_url'] == "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
    assert d["generated_utc"] < source["requested_utc"] < source["seen_utc"] == associated["seen_utc"]
    assert source['observed_items'] == scope['observed_items'] == source["items_with_publication_field"] == 38
    assert source['repeated_fields'] == 0
    f = source['fields_populated']
    assert [f[key] for key in ('ResumptionDate', 'ResumptionQuoteTime', 'ResumptionTradeTime')] == [25, 25, 24]
    assert [f[key] for key in ('Market','ReasonCode','HaltDate','HaltTime')] == [38]*4
    lo, hi = map(date.fromisoformat, scope['window_inclusive'])
    assert (hi-lo).days == 89
    totals = source['dates_in_halt_field']
    dates = {datetime.strptime(k,"%m/%d/%Y").date(): n for k,n in totals.items()}
    assert sum(dates.values()) == 38 and max(dates) == hi
    assert sum(n for t,n in dates.items() if lo <= t <= hi) == scope['effective_dates_in_window'] == 30
    assert sum(n for t,n in dates.items() if t < lo) == scope['effective_dates_before_window'] == 8
    assert len(items) == len({fact["id"] for fact in items}) == 2
    assert set(scope['named_M1_review']) == {'ONCY','LGHL','VRAX','SLBT','RENX'}
    assert len([x for x in d['rows'] if x["country"]=="US"]) == scope["inventory_us"] == 8852
    keys = set("id issuer listings category headline fact watch url source published_date published_utc seen_utc related_date supersedes".split())
    for item, att in zip(items, associated["facts"], strict=True):
        assert set(item) == keys and item['category'] == 'halt'
        assert re.fullmatch('[a-z0-9-]{1,64}', item['id']) and item['id'] == att['id']
        assert all(0 < len(t) <= 240 and not re.search(r'[<>\x00-\x1f]', t)
                   for t in item.values() if isinstance(t,str))
        assert item['url'] == source['url'] and item['seen_utc'] == source['seen_utc']
        assert item['published_utc'] is item['supersedes'] is att['resumption_confirmed'] is None
        assert item['published_date'] == att['publication_day'] == '2026-12-29'
        assert lo <= date.fromisoformat(item['published_date']) <= hi
        assert item['related_date'] == '2026-12-30'
        assert att['reason'] == 'M1' and att['halt_day'] == '2026-12-29'
        assert att["quote_schedule"] == att['trading_schedule'] == "2026-12-30 08:00:00"
        assert att['halt_clock'] == {'LGHL':'20:56:00.063', 'ONCY':'20:56:00.010'}[att['symbol']]
        assert item['issuer'] == att['issuer']
        assert item['listings'] == [{k:att[k] for k in ('country','venue','symbol','instrument_id')}]
        found = [x for x in d['rows'] if (x['country'],x['venue'],x['symbol']) == ('US','XNAS',att['symbol'])]
        assert len(found)==1 and len([x for x in d['rows'] if x.get('issuer_id')==att["instrument_id"]])==1
        listing = found[0]
        assert listing['issuer_id']==att['instrument_id'] and listing['kind']==att['kind'] and listing['line']==att['line']
        assert listing['name'].split(" - ")[0] == att['issuer']
        assert listing['name'].split(" - ")[1] == {'LGHL':'American Depositary Share','ONCY':'Common Stock'}[att['symbol']]
    owners = read('Owners.json')
    assert len(owners)==3 and {o['id'] for o in owners}=={'execution','stop_gap','critic'}
    assert all((P/o['file']).is_file() for o in owners)
    clock = runpy.run_path(str(P/'stop_gap/chronology.py'))['check']()
    ids = runpy.run_path(str(P/'critic/check.py'))['check']()
    return dict(aggregate_items=38, historical_attestations=2,
                confirmed_resumptions=0, current_status=None, provider_replay_available=False,
                chronology_synthetic=clock['synthetic'], identity_synthetic=ids['synthetic_positive'] + ids['synthetic_refused'])


if __name__=="__main__":
    print(json.dumps(check(), sort_keys=True))
