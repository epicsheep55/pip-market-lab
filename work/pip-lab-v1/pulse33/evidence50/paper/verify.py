"""Offline check. Executes only the local auditing code pinned below."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
PINS={
    "projection.py":"09d4d47198beeb07097de4630b563845622a6131ffaae164f67ab513225b69b3",
    "controls/proof.py":"88bbadcf51f97e6be840f107fb585d425367d9c5f75f3c42fdf69b243100dfe7",
    "critic/proof.py":"c32ccb34a12f8fdcaee9040311506d9ba92b798a77a22251cf7595d69564808c",
}


def need(ok,what):
    if not ok: raise ValueError(what)


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode("ascii")


def reviewer(name):
    path=HERE/name
    need(path.resolve()==path and sha256(path.read_bytes()).hexdigest()==PINS[name],"review source changed")
    return runpy.run_path(str(path))["proof"]()


def audit():
    projection=reviewer("projection.py")
    controls=reviewer("controls/proof.py")
    critic=reviewer("critic/proof.py")
    need(critic["checks"]==61 and controls["checks"]==80,"missing test")
    by_version={}
    for version,src in (("original","ReaderSource.txt"),("revision","Revision.txt")):
        captures=controls[version]
        calls=critic[version]
        fields=projection[src]
        need(calls["reader_sha256"]==captures["source_sha256"]==fields["source_sha256"],"inconsistent version")
        need(calls["live_authority"] is False and calls["direct_account_or_order_call"] is False,"scope")
        need(calls["reads_by_mode"]==dict(check=["get_clock","get_news","get_stock_latest_quote","get_market_movers"],
             entry=["get_clock","get_news","get_stock_latest_quote"],exit=["get_clock","get_stock_latest_quote"]),"call change")
        need(calls["duplicate_tool_list_rejected"] is False and
             calls["duplicate_server_rejected"] is (version=="revision"),"inventory behavior")
        groups=["valid","rejected","masked","accepted_malformed"]
        counts={k:len(captures[k]) for k in groups}
        need(sum(counts.values())==captures["checks"]==40 and
             len(set().union(*(set(captures[k]) for k in groups)))==40,"packet count")
        need(counts==dict(zip(groups,[4,14,5,17] if version=="original" else [4,21,1,14])),"expected controls")
        need({"plus_30s_one_ns","invalid_offset"}<=set(captures["accepted_malformed"]),"clock command")
        need(len(fields["row_errors_erased"])==8,"missing error control")
        by_version[version]=dict(packet_counts=counts,projection=fields,calls=calls,captures=captures)
    return dict(scope="Offline source review and invented packets only",reviewers=PINS,
        data=by_version,application_launched=False,actual_network_requests=0,
        historical_market_or_order_data_used=False,broker_permissions_verified=False,
        actual_privileges=None,approval=False,policy="Market calls only in the reviewed control flow.",
        caveat="This audit covers neither later reader revisions nor the field-level acceptance screen.")


FINAL={
    "controls/final.py":"53c00fa9c974b3ffbcaaa647fd749e108c2cbd83234ab929c573894015ba75eb",
    "critic/final.py":"5636769a46100e424fec003f072271c9baed37b12c24fadbb4035ff4a49df96c",
    "final_projection.py":"a628eb050c69d3ee85dc81baf30d2252087bcdfbf01611000401d11d693653e9"
}


def selected(current):
    def run(part):
        p=HERE/part
        need(p.resolve()==p and sha256(p.read_bytes()).hexdigest()==FINAL[part],"final audit code changed")
        return runpy.run_path(str(p))["proof"]()
    lead=run("final_projection.py")
    boundary=run("controls/final.py")
    calls=run("critic/final.py")
    need(lead["sha256"]==boundary["source_sha256"]==calls["reader_sha256"],"final source disagreement")
    need(boundary["checks"]==46 and calls["checks"]==33 and len(lead["rejections"])==25,"missing tests")
    need(calls["direct_account_or_order_call"] is False and calls["live_authority"] is False and
         calls["reads"]==current["data"]["revision"]["calls"]["reads_by_mode"]["check"],"change in scope")
    need(all(calls[k] is True for k in ("duplicate_tool_list_rejected","duplicate_enabled_name_rejected",
         "duplicate_server_rejected")),"repeated inventory")
    need({"11:59:29.999999999Z","12:00:30.000000001Z","13:14:00+00:74","duplicate"}<=set(boundary["rejected"]),
         "clock regression")
    need(boundary["retained"]==["conflicting_quote","impossible_news_date"],"screen boundary changed")
    return dict(scope="Invented data and source only. Checks overlap. No brokerage privileges established.",
         reader_sha256=lead["sha256"],reviewers=FINAL,controls=boundary,projection=lead,critic=calls,
         original_comparison_sha256=sha256(canonical(current)).hexdigest(),actual_network_requests=0,
         data_quality_screened=False,actual_privileges=None,orders=0,approval=False)


if __name__=="__main__":
    result=audit()
    expected=(HERE/"Result.json").read_bytes()
    need(canonical(result)==expected,"check changed")
    new=canonical(selected(result))
    need(new==(HERE/"Final.json").read_bytes(),"final proof changed")
    print(json.dumps(dict(result_sha256=sha256(expected).hexdigest(),
        cases={k:v["packet_counts"] for k,v in result["data"].items()},
        initial_access_review_checks=61,final_sha256=sha256(new).hexdigest(),
        broker_permissions_verified=False,approved=False),sort_keys=True))
