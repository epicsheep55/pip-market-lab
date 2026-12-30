"""Verify archived previews and cross-check independent test receipts. Python 3.12."""
from pathlib import Path
from decimal import Decimal
import hashlib
import base64
import json
import re
import sys

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
LAB = TEAM.parents[1]
hashes = {}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def receipt(name):
    data = (TEAM/name).read_bytes()
    hashes[name] = sha(data)
    return json.loads(data)


def check_bees():
    windows = receipt("lead/Bee-windows.json")
    math = receipt("result_math/Bee-baselines.json")
    other = receipt("copy_critic/Second-b93e9646fb2d.json")
    assert windows["source_sha256"] == math["source_sha256"] == other["hourly_csv_sha256"]
    for key, bc in other["series"].items():
        own = windows[key]
        alt = math["series"][key]
        assert own["nominal_cents"] == alt["nominal"]["baseline"] == 100*bc["allocation_dollars"]
        assert own["peak_cents"] == alt["peak"] == Decimal(bc["observed_high"])*100
        assert own["end_mark_cents"] == alt["last"] == Decimal(bc["last_mark"])*100
        assert own["peak_utc"] == [alt["peak_utc"]] == [bc["high_at"]]
        assert own["longest_above"] == [*bc["first_and_last_utc"], bc["longest_group_readings"]]
        assert len(own["consecutive_runs_above"]) == bc["separate_groups"]
        assert sum(own[k] for k in ("above","equal","below")) == 632
        for k in ("above","equal","below"):
            assert own[k] == alt["nominal"][k] == bc[k]
    assert len(other["series"]) == 4


def main():
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    version, token, checker = sys.argv[1:]
    assert re.fullmatch(r"[0-9]+",version) and re.fullmatch(r"[0-9a-f]{12}",token)
    assert re.fullmatch(r"[0-9]+",checker)
    preview = LAB / "results_room" / f"View-{token}.html"
    digest = sha(preview.read_bytes())
    assert digest.startswith(token)
    html = preview.read_text("utf-8")
    script, = re.findall(r"<script>(.*?)</script>",html,re.S)
    assert "sha256-"+base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() in html
    assert "connect-src 'none'" in html and "form-action 'none'" in html and not re.search(r"<(form|iframe)\b",html,re.I)
    states = receipt(f"lead/States-{token}.json")
    switches = receipt(f"lead/Preview{version}.json")
    math = receipt(f"result_math/Checks-v{checker}-{token}.json")
    sweep = receipt(f"accessibility/Sweep{int(version):02d}.json")
    geometry = receipt(f"chart_gaps/View-{token}-Geometry.json")
    timeline = receipt(f"chart_gaps/View-{token}-Timeline.json")
    taps = receipt(f"chart_gaps/View-{token}-Touch.json")
    assert digest == states["digest"] == switches["page"] == math["preview_sha256"] == sweep["sha256"]
    assert digest == geometry["sha256"] == timeline["sha256"]
    assert not states["issues"] and len(states["screens"]) == 3
    assert all(len(row["samples"])==24 and row["ledgerRows"]==968 for row in states["screens"])
    assert all(not row["problems"] and len(row["visits"])==13 for row in switches["runs"])
    assert all(sha((LAB/source).read_bytes()) == signature for source,signature in states["localSources"].items())
    assert not math["numeric_mismatches"] and not math["cautions"] and len(math["views"])==24
    assert sweep["checked"]==600 and not sweep["errors"]
    assert len(geometry["pages"])==48 and not geometry["errors"]
    assert timeline["total"] == math["counts"]["chart reading"] == 7712
    assert {(r["action"],r["hours"]) for r in taps if r["mode"]=="saved" and r["pass"]} == {
            (a,h) for a in ("click","tap") for h in (15,76)}
    check_bees()
    data = {"preview":digest,"version":int(version),"states":24,"local_sources":len(states["localSources"]),
            "numeric_checks":sum(math["counts"].values()),"chart_readings":timeline["total"],
            "layout_checks":sweep["checked"],"receipts":hashes,"reader":sha(Path(__file__).read_bytes())}
    frozen = (json.dumps(data,indent=2)+"\n").encode("utf-8")
    dest = HERE / f"Reviewed-{token}.json"
    if dest.exists():
        assert dest.read_bytes()==frozen, "Keep original receipts and create a separate retest."
    else:
        with dest.open("xb") as f:
            f.write(frozen)
    print("Checks matched for",token,data["numeric_checks"],"numeric and labeling checks.",data["local_sources"],"local sources.")


if __name__ == "__main__":
    main()
