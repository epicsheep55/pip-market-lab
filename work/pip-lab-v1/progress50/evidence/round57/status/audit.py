"""Compare the two archived page strings with the sealed optional index.

No page scripts run. Track membership comes from displayed group IDs, without
reading order values. Source timestamps are compared as decimal seconds.
"""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[6]
LAB = "work/pip-lab-v1/progress50/evidence/"
SOURCES = {
    LAB+"round55/Index.json": "ded030674a0f067e5ad4220380d72c77cc11d3e448429757ce0687c2e1a4aec4",
    LAB+"round55/Summary.json": "86ff2dc6c54df983efd34f7930aaaa04afe7b224595d6a1ec91e68ff5adf8207",
}
PAGES = {"Roadmap":"648852dd22d3b25ebfc9d33c4d6da84d62b25322daaa54a60e539ff2eb3e9b7f",
         "ScanReview":"3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28"}


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _sealed(name):
    relative = LAB + "round55/" + name + ".json"
    pin = SOURCES[relative]
    path = ROOT / relative
    _need(path.resolve() == path and path.is_relative_to(ROOT), "unexpected source path")
    body = path.read_bytes()
    _need(sha256(body).hexdigest() == pin, "different sealed source")
    return json.loads(body)


def _packet(html):
    record = json.loads(html.split("const packet=", 1)[1].split(";\nconst $=", 1)[0])["observed"]
    _need(record["fictional"] is False, "fictional sample")
    return record["model"]


def _views(model, summary):
    global_view = model["groups"]
    tracks = model["tracks"]
    n = len(model["rows"])
    _need(n == len(global_view) == 60 and len(tracks) == 22, "different view counts")
    mapping = {}
    for key, track in enumerate(tracks):
        prior = None
        for group in track["groups"]:
            i = group["first"]
            _need(type(i) is int and 0 <= i < n and i not in mapping
                  and (prior is None or prior < i) and group["prior"] == prior,
                  "broken selected view order or predecessor")
            _need(group == global_view[i] and group["indices"] == [i]
                  and group["last"] == i and group["count"] == 1, "view disagreement")
            mapping[i] = key
            prior = i
    _need(len(mapping) == n and summary["lost_rows"] == 0
          and summary["both_views_verified"] is True and summary["source_unchanged"] is True,
          "missing reviews")
    for key in ("global_view", "selected_total"):
        _need(summary["original"][key] == dict(rows=n, groups=n, joined=0,
                                               multirow_groups=0, singletons=n), "view receipt differs")
    return mapping


def _inspect(model, index, summary):
    tracks = _views(model, summary)
    items, rows = index["items"], model["rows"]
    _need(len(items) == len(rows), "index length differs")
    last_market, last_change, last_material = {}, {}, {}
    kinds = {key:[] for key in ("first","repeat","material","unverified","refresh","unchanged",
                               "size_switch","gap","unknown")}
    timed, other, same, chronology = [], [], [], []
    for i, (item, row, group) in enumerate(zip(items, rows, model["groups"], strict=True)):
        track = tracks[i]
        market = (row["asset"], row["pool"])
        previous = group["prior"]
        prev_market = last_market.get(market)
        switch = prev_market is not None and tracks[prev_market] != track
        _need(item["i"] == row["i"] == group["first"] == i
              and item["at"] == row["at"] and item["migration_at"] == row["migration_at"]
              and item["state"] == group["state"] and item["changed"] == group["changed"],
              "review or timestamp changed")
        _need((item["prior"],item["market_prior"],item["prior_change"],item["prior_material"])
              == (previous, prev_market, last_change.get(track), last_material.get(track))
              and item["size_switch"] is switch, "incorrect history link")
        if market == (rows[10]["asset"], rows[10]["pool"]):
            chronology.append(i)
        if switch:
            kinds["size_switch"].append(i)
        if item["unknown"]:
            kinds["unknown"].append(i)
        if previous is None:
            kind = "first"
            _need(not item["changed"] and item["elapsed_s"] is None and not item["gap"],
                  "invalid first visit")
        else:
            kinds["repeat"].append(i)
            before = rows[previous]
            dt = Decimal(str(row["at"])) - Decimal(str(before["at"]))
            cycles = row["cycle"] - before["cycle"] - 1
            _need(Decimal(item["elapsed_s"]) == dt and item["cycle_gap"] == cycles
                  and item["gap"] is (cycles != 0 or not 0 < dt <= 120), "incorrect elapsed time or gap")
            if item["gap"]:
                kinds["gap"].append(i)
            changed = group["changed"]
            time_only = changed == ["migration_at"]
            _need(("migration_at" in changed) == (row["migration_at"] != before["migration_at"]),
                  "inconsistent change to the evidence clock")
            (timed if time_only else other if changed else same).append(i)
            advanced = (row["migration_at"] is not None and before["migration_at"] is not None
                        and row["migration_at"] > before["migration_at"])
            _need(item["advanced"] is advanced, "migration clock direction mismatch")
            if changed:
                last_change[track] = i
            if item["unknown"]:
                kind = "unverified"
            elif (time_only and advanced and not switch and not items[previous]["unknown"]
                  and all(r["veto"] and not r["quote"] for r in (before,row))):
                kind = "refresh"
            else:
                kind = "material" if changed or switch else "unchanged"
        _need(kind == item["kind"], "wrong repeat classification")
        kinds[kind].append(i)
        if kind == "material":
            last_material[track] = i
        last_market[market] = i
    _need(chronology == [2,3,8,10,22] and tracks[3] == tracks[10] != tracks[8]
          and tracks[2] == tracks[8] == tracks[22], "wrong market sequence")
    _need(summary["raw_repeat_types"] == dict(timestamp_only=len(timed), other_changes=other,
                                             no_field_change=same), "raw repeat counts differ")
    _need(index["counts"] == summary["counts"] and
          all(index["jumps"][k] == v and len(v) == index["counts"][k] for k,v in kinds.items())
          and all(index["jumps"][k] == v for k,v in summary["direct_jumps"].items()),
          "change jump mismatch")
    _need(len(timed) == 34 and set(timed)-set(kinds["refresh"]) == {10}
          and kinds["refresh"] == [i for i in timed if i != 10]
          and other == [8,22,58] and kinds["material"] == [8,10,22,58]
          and same == kinds["unverified"] == [55] and not kinds["unchanged"],
          "raw and optional partitions differ")
    return dict(original_rows=len(rows), first=len(kinds["first"]), repeats=len(kinds["repeat"]),
                timestamp_only=len(timed), neutral_refreshes=len(kinds["refresh"]),
                original_jump_ids=other, material_ids=kinds["material"], unverified_ids=same,
                neutral_with_gap=len(set(kinds["refresh"]) & set(kinds["gap"])), market_order=chronology)


def proof(roadmap_html: str, scan_html: str):
    for key, page in (("Roadmap", roadmap_html), ("ScanReview", scan_html)):
        _need(sha256(page.encode()).hexdigest() == PAGES[key], "unexpected archived page")
    index, summary = _sealed("Index"), _sealed("Summary")
    model = _packet(scan_html)
    content = json.dumps(model, sort_keys=True, separators=(",",":")).encode()
    _need(index["source_sha256"] == summary["model_sha256"] == sha256(content).hexdigest()
          and summary["index_sha256"] == SOURCES[LAB+"round55/Index.json"], "unlinked source")
    facts = _inspect(model, index, summary)
    roadmap = json.loads(roadmap_html.split("const model=",1)[1].split(";\nconst get=",1)[0])
    _need([x["i"] for x in roadmap["shifted"]] == facts["market_order"]
          and "if(q.i===10)box.className='resumed'" in roadmap_html
          and "For 34, only the evidence time had changed" in roadmap_html
          and "33 routine refreshes, four changes to inspect and one unverified repeat" in roadmap_html,
          "missing roadmap contrast or reappearance marker")
    _need("g.changed.length===1&&g.changed[0]==='migration_at'" in scan_html
          and "check=groups.filter(q=>q.changed.length&&!timeOnly(q))" in scan_html
          and "for(const g of check)" in scan_html and "button.dataset.target=String(j)" in scan_html,
          "the archived jump rule differs")
    return dict(result="34 timestamp-only repeats include #10. The size switch leaves 33 neutral refreshes. Both views retain all 60 rows.",
                issues=["Roadmap should say ‘Only the pool-check time changed from #3 to #10. Review #8 used a different size in between.’",
                        "Scan Review should say ‘1 had no recorded field change and remained unverified’ for this sample. Its original jumps omit #10 by design."],
                counts=facts)
