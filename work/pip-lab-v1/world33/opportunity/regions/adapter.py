"""OpenFIGI public inventory, one FIGI-ordered page per preselected venue."""
from collections import Counter
import http.client
from pathlib import Path
import re
import runpy
import time

HERE = Path(__file__).resolve().parent
lib = runpy.run_path(str(HERE.parent / "adapter.py"))
encode, decode, sha, utc = (lib[k] for k in ("encode", "decode", "sha", "utc"))
SOURCE = "openfigi_regions"
VENUES = {
    "XLON": ("GB", ("LN", "LI")), "XTKS": ("JP", ("JT",)),
    "XTSE": ("CA", ("CT",)), "BVMF": ("BR", ("BS",)), "XJSE": ("ZA", ("SJ",)),
    "XPAR": ("FR", ("FP",)), "XASX": ("AU", ("AT", "AN")), "XMEX": ("MX", ("MF",)),
    "XETR": ("DE", ("GY",)), "XHKG": ("HK", ("HK",)), "XNSE": ("IN", ("IS",)),
    "XMIL": ("IT", ("IM",)), "XSHG": ("CN", ("CG",)), "XAMS": ("NL", ("NA",)),
    "XSES": ("SG", ("SP",)), "XSWX": ("CH", ("SE",))
}
WALL = 360


def query(mic):
    if mic not in VENUES:
        raise ValueError("unknown_mic")
    return dict(lib["QUERY"], micCode=mic)


def capture(directory, fetch=lib["request"], clock=time.monotonic, wait=time.sleep):
    directory.mkdir()
    plan_hash = sha((HERE / "Plan.md").read_bytes())
    receipt = dict(source=SOURCE, plan_sha256=plan_hash, started_utc=utc(),
                   calls=[], stop="end", venues=list(VENUES))
    start = clock()
    for mic in VENUES:
        if receipt["calls"]:
            if clock() - start + lib["INTERVAL"] + 1 >= WALL:
                receipt["stop"] = "time_limit"
                break
            wait(lib["INTERVAL"])
        remaining = WALL - (clock() - start)
        if remaining < 1:
            receipt["stop"] = "time_limit"
            break
        body = query(mic)
        info = {"mic": mic, "query": dict(body), "sent_utc": utc(), "sent_ms": int((clock()-start)*1000)}
        receipt["calls"].append(info)
        try:
            reply = fetch(body, remaining)
            info.update(received_utc=utc(), received_ms=int((clock()-start)*1000))
            if "stop" in reply or clock() - start > WALL:
                info["stop"] = receipt["stop"] = reply.get("stop", "time_limit")
                break
            raw = reply["raw"]
            records, total, cursor = lib["check_page"](raw)
            kept = encode({"data": records, "total": total, "more": cursor is not None})
        except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
            issue = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z_]{3,35}", str(exc)) else type(exc).__name__
            info.update(received_utc=utc(), received_ms=int((clock()-start)*1000))
            info["stop"] = receipt["stop"] = issue
            break
        filename = mic + ".json"
        (directory / filename).write_bytes(kept)
        info.update(file=filename, response_sha256=sha(raw), bytes=len(raw), stored_sha256=sha(kept),
                    records=len(records), total=total, more=cursor is not None)
    receipt["retrieved_utc"] = utc()
    (directory / "receipt.json").write_bytes(encode(receipt))
    return receipt


def rejection(mic, r):
    if r.get("exchCode") not in VENUES[mic][1] or r.get("micCode", mic) != mic:
        return "wrong_exchange"
    if (r.get("marketSector"), r.get("securityType"), r.get("securityType2")) != (
            "Equity", "Common Stock", "Common Stock"):
        return "wrong_type"
    ids = [r.get(k) for k in ("figi", "compositeFIGI", "shareClassFIGI")]
    if not all(map(lib["valid_figi"], ids)):
        return "invalid_identifier"
    if len(set(ids)) != 3:
        return "ambiguous_hierarchy"
    for key, bound in (("name", 256), ("ticker", 64)):
        value = r.get(key)
        if type(value) is not str or not value or value != value.strip() \
                or not value.isprintable() or len(value) > bound:
            return "invalid_" + key
    return None


def normalize(pages):
    """Keep provider punctuation as serialized data, never a formula or executable."""
    rows, selected = [], []
    dropped = {mic: Counter() for mic in pages}
    for mic, records in pages.items():
        for r in records:
            issue = rejection(mic, r)
            if issue:
                dropped[mic][issue] += 1
            else:
                selected.append((mic, r))
    counts = Counter(r["figi"] for _,r in selected)
    for mic, r in selected:
        if counts[r["figi"]] != 1:
            dropped[mic]["repeated_figi"] += 1
            continue
        rows.append(dict(
            source=SOURCE, country=VENUES[mic][0], venue=mic, symbol=r["ticker"], name=r["name"],
            kind="common", isin=None, issuer_id=None, sector=None, asof=None, currency=None,
            price=None, price_kind="none", prior=None, prior_asof=None, volume=None,
            figi=r["figi"], composite_figi=r["compositeFIGI"], shareclass_figi=r["shareClassFIGI"],
            exch_code=r["exchCode"], dual_listed=None))
    return rows, {mic: dict(c) for mic,c in dropped.items()}


def reconstruct(directory):
    base = directory / "evidence"
    manifest = (base / "receipt.json").read_bytes()
    receipt = decode(manifest)
    plan_hash = sha((HERE / "Plan.md").read_bytes())
    calls = receipt["calls"]
    if receipt["source"] != SOURCE or receipt["venues"] != list(VENUES) \
            or receipt["plan_sha256"] != plan_hash or len(calls) > len(VENUES) \
            or (receipt["stop"] == "end" and len(calls) != len(VENUES)):
        raise ValueError("plan_mismatch")
    hashes = {"evidence/receipt.json":sha(manifest)}
    pages, details = {}, {}
    previous = None
    for i, mic in enumerate(VENUES):
        summary = details[mic] = {"country": VENUES[mic][0], "expected_codes": list(VENUES[mic][1]),
                                  "status": "unattempted", "observed_records": None, "rows": 0,
                                  "excluded": {}, "more": None, "reported_total": None}
        if i >= len(calls):
            continue
        info = calls[i]
        if info["mic"] != mic or encode(info["query"]) != encode(query(mic)):
            raise ValueError("query_mismatch")
        if not (type(info["sent_ms"]) is type(info["received_ms"]) is int
                and 0 <= info["sent_ms"] <= info["received_ms"]
                and (previous is None or info["sent_ms"] - previous >= lib["INTERVAL"] * 1000)):
            raise ValueError("bad_pacing")
        previous = info["received_ms"]
        if "stop" in info:
            if i+1 != len(calls) or info["stop"] != receipt["stop"] or receipt["stop"] == "end":
                raise ValueError("unexpected_continuation")
            summary.update(status="unavailable", issue=info["stop"])
            continue
        filename = mic + ".json"
        body = (base / filename).read_bytes()
        if info["file"] != filename or sha(body) != info["stored_sha256"]:
            raise ValueError("page_mismatch")
        hashes["evidence/" + filename] = sha(body)
        items, total, _ = lib["check_page"](body)
        retained = decode(body)
        if set(retained) != {"data","more","total"} or type(retained["more"]) is not bool \
                or retained["more"] is not info["more"] or len(items) != info["records"] \
                or total != info["total"] or not 0 < info["bytes"] <= lib["MAX_BYTES"]:
            raise ValueError("metadata_mismatch")
        pages[mic] = items
        summary.update(status="first_page", observed_records=len(items),
                       reported_total=total, more=info["more"])
    rows, excluded = normalize(pages)
    counts = Counter(r["venue"] for r in rows)
    for mic, records in pages.items():
        details[mic].update(rows=counts[mic], excluded=excluded[mic])
        if counts[mic] + sum(excluded[mic].values()) != len(records):
            raise ValueError("bookkeeping_error")
    output = b"".join(encode(r) for r in rows)
    hashes["rows.jsonl"] = sha(output)
    source = dict(
        source=SOURCE, sources=[lib["URL"], lib["DOC"], "https://www.openfigi.com/about/exchange-codes"],
        retrieved_utc=receipt["retrieved_utc"], started_utc=receipt["started_utc"], asof=None,
        status="partial" if rows else "unavailable", rows=len(rows), hashes=hashes,
        observed_records=sum(map(len, pages.values())), calls=len(calls), pages=len(pages),
        stop=receipt["stop"], venues=details, plan_sha256=plan_hash,
        scope="One OpenFIGI service-ordered first page per planned MIC. Common-stock identifiers only.",
        units="Identifiers only. No price, quoted currency, effective date, prior close or volume.",
        limitations=[
            "Biased FIGI order, up to 100 records per query. No second pages.",
            "Provider totals can include out-of-scope records and do not measure active listings.",
            "Legacy records can survive the unlisted-equity filter. No active status has been verified.",
            "Market country describes the selected venue. Share classes and symbols may repeat.",
            "Only predeclared venue codes and valid, distinct FIGI levels are retained."],
        terms="OpenFIGI public anonymous filter. FIGIs dedicated to the public domain. "
              "FAQ permits associated open metadata reuse. This study retains private projections.",
        terms_urls=[lib["TERMS"], lib["FAQ"], lib["DOC"]])
    return output, encode(source)


def publish(directory):
    data, source = reconstruct(directory)
    for filename, payload in (("rows.jsonl", data), ("source.json", source)):
        with (directory / filename).open("xb") as out:
            out.write(payload)


def collect(destination: Path):
    if not destination.is_dir() or any(destination.iterdir()):
        raise ValueError("empty_existing_directory_required")
    capture(destination / "evidence")
    publish(destination)
