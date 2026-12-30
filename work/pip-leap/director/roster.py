"""Validate first-hand staffing reports and gather both task outcomes per person."""
import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEADS = {
    "edge": "trend revert breakout relative lowvol volume sma breadth laggard timing account control power risk stress",
    "execution": "lamports rent spread exit capital minsize dust failure tips solfx reuse transfers curve slip reserve",
    "signals": "cutoffs category veto_a veto_b abstain dependency breadth lookahead warmup effect check_c2 persistence daymix baseline null_model",
    "creatives": " ".join(f"v{i:02d}" for i in range(1, 16)),
    "engineering": "ohlc fresh duplicates nonfinite veto sizing volume timing identity spread instrument ranking indicators malformed replay",
    "critics": "rate veto capital horizon cutoff forecast selection fees lamports drawdown intrabar concurrency benchmark crossvenue concentration",
    "product": "hierarchy budget veto palette access mobile calendar separation print provenance offline chart friction uncertainty readability",
    "research": "spot_filters fee_currency public_archive orderbook sol_costs dex_friction skill_persist retail_losses passive_null test_selection alt_candles alt_archive maker_queue momentum_null",
}

def read_rows(lead, members):
    roster = HERE.parent / lead / "roster.json"
    if not roster.is_file():
        return []
    data = json.loads(roster.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        for key in ("agents", "roster", "workers", "contributors"):
            if key in data:
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError(f"{lead} list expected")
    records = {}
    for row in data:
        name = row["name"].rsplit("/", 1)[-1]
        if name not in members or name in records:
            raise ValueError(f"{lead} unrecognized or duplicate {name}")
        data_row = {k: row[k].strip() for k in ("task1", "outcome1", "task2", "outcome2")}
        for key, value in data_row.items():
            if not value or value.lower() in {"pending", "tbd", "unassigned", "done", "n/a"}:
                raise ValueError(f"{lead}/{name} {key} missing")
        if data_row["task1"] == data_row["task2"] or data_row["outcome1"] == data_row["outcome2"]:
            raise ValueError(f"{lead}/{name} identical rounds")
        records[name] = {"team": lead, "name": name, **data_row}
    if set(records) != set(members):
        raise ValueError(f"{lead} missing {set(members) - set(records)}")
    return [records[m] for m in members]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--partial", action="store_true", help="allow missing teams while collecting results")
    args = ap.parse_args()
    assert len(LEADS) == 8 and sum(map(lambda s: len(set(s.split())), LEADS.values())) == 119
    names = ["/root/research_director"]
    rows, missing = [], []
    for lead, names_s in LEADS.items():
        names.append(f"/root/research_director/{lead}")
        members = names_s.split()
        assert len(members) == (14 if lead == "research" else 15)
        names.extend(f"/root/research_director/{lead}/{name}" for name in members)
        try:
            records = read_rows(lead, members)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            if not args.partial:
                raise
            print(f"Invalid draft for {lead}: {exc}")
            records = []
        if not records:
            missing.append(lead)
        rows.extend(records)
    assert len(set(names)) == 128
    (HERE / "staffing.json").write_text(json.dumps({
        "source": "Lead staffing reports, counts include the director and eight leads, exclude the supervising root",
        "agents": names,
        "count": len(names),
        "workers_with_both_outcomes": len(rows),
        "uncollected_team_logs": missing,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"128 unique names, {len(rows)}/119 reports with two rounds, outstanding {missing}")
    if not args.partial:
        if missing:
            raise ValueError(f"Missing logs {missing}")
        with (HERE / "rounds.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        (HERE / "rounds.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

if __name__ == "__main__":
    main()
