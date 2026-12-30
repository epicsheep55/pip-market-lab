"""Locked PIP-249 follow-up. For ranking only, aggregate active intervals by hour."""
import csv
from datetime import datetime, timezone
import calendar
import io
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from archive import Book, Bar, DAY, D, digest, ensure, source_files, read_month, load_daily, ZERO
from replay import calculate, write_new, bake, metadata, stamp

PLAN_SHA = "fe7de18d8e38ab42d8eb1303ccaf7998f01212117ce377f4866b00ad63acbc93"
PLAN = ROOT.parents[1]/"cadence"/"Plan.md"


def load_five(symbol, dt, path, book):
    raw = path.read_bytes()
    proof = path.with_suffix(".zip.CHECKSUM").read_bytes()
    ensure(proof.decode("ascii").split()==[digest(raw),path.name],path.name)
    book.receipts[path.name] = [digest(raw), digest(proof)]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        item, = z.infolist()
        ensure(item.filename == path.stem + ".csv" and item.file_size < 2400000 and not item.flag_bits & 1,
               "ZIP layout")
        data = csv.reader(io.StringIO(z.read(item).decode("ascii")),strict=True)
        count = book.stats[symbol]
        count["bundles"] += 1
        for i in range(calendar.monthrange(dt.year,dt.month)[1]):
            day = dt + i * DAY
            usable = []
            active_hours = set()
            for slot in range(288):
                record = next(data)
                actual, ending = int(record[0]), int(record[6])
                start = ((day-ZERO).days*86400+slot*300)*1_000_000
                ensure(len(record)==12 and actual==start and ending==start+299_999_999,"five-minute grid")
                count["observed"] += 1
                bar = Bar(*map(D,record[1:6]))
                quote = D(record[7])
                if not int(record[8]):
                    ensure(bar.base == quote == 0,"inactive volume")
                    count["inactive"] += 1
                    continue
                ensure(0 < bar.low <= min(bar.opening,bar.closing) <= max(bar.opening,bar.closing)
                       <= bar.high and bar.base > 0 and quote > 0,"active price")
                ensure(bar.base * bar.low * D(".999") <= quote <= bar.base * bar.high * D("1.001"),
                       "active turnover")
                if slot==0:
                    book.openings[symbol,day] = bar.opening
                if slot==287:
                    book.closings[symbol,day] = bar.closing
                usable.append(bar)
                active_hours.add(slot//12)
                count["usable"] += 1
            if len(active_hours)==24:
                # Mutate history only. A missing endpoint remains unavailable for marks and orders.
                book.days[symbol][day] = Bar(usable[0].opening,max(x.high for x in usable),
                                             min(x.low for x in usable),usable[-1].closing,sum(x.base for x in usable))
                if (symbol,day) not in book.openings:
                    count["complete_without_open"] += 1
                if (symbol,day) not in book.closings:
                    count["complete_without_close"] += 1
        ensure(next(data,None) is None,"unexpected trailing rows")


def read():
    tape = Book()
    load_daily(tape)
    for token,month,secs,path in source_files():
        if secs==300:
            load_five(token,month,path,tape)
        else:
            read_month(token,month,secs,path,tape)
    prior = json.loads((ROOT.parent/"Coverage.json").read_bytes())
    now = tape.receipt()
    ensure(prior["digest_of_monthly_checks"]==now["digest_of_monthly_checks"],"inputs changed")
    for token, row in prior["by_symbol"].items():
        if token in ("BONK","ORCA","WIF"):
            ensure(now["by_symbol"][token]["full_days"]>=row["full_days"],"lost day")
        else:
            ensure(now["by_symbol"][token]==row,"other sources changed")
    return tape


def main():
    action, = sys.argv[1:]
    ensure(action in ("lock","score","check"),"action")
    ensure(digest(PLAN.read_bytes())==PLAN_SHA,"plan")
    pins = dict(plan=PLAN_SHA,trial=digest(Path(__file__).read_bytes()),base=metadata(),
                original=digest((ROOT.parent/"Receipt.json").read_bytes()))
    lock = ROOT/"Lock.json"
    if action == "lock":
        write_new(lock,bake(dict(utc=stamp(),pins=pins)))
        print("Locked",digest(lock.read_bytes()))
        return
    ensure(json.loads(lock.read_bytes())["pins"]==pins,"method changed")
    start = ROOT/"Started.json"
    if action=="score":
        write_new(start,bake(dict(utc=stamp(),seal=digest(lock.read_bytes()))))
    results = calculate(read())
    outputs = {name:digest(blob) for name,blob in results.items()}
    receipt = ROOT/"Receipt.json"
    evidence = dict(lock=digest(lock.read_bytes()),started=digest(start.read_bytes()),files=outputs)
    if action=="score":
        for name,blob in results.items():
            write_new(ROOT/name,blob)
        write_new(receipt,bake(dict(utc=stamp(),evidence=evidence)))
    ensure(json.loads(receipt.read_bytes())["evidence"]==evidence,"receipt")
    for name,blob in results.items():
        ensure((ROOT/name).read_bytes()==blob,name)
    print("Checked",digest(receipt.read_bytes()))


if __name__=="__main__":
    main()
