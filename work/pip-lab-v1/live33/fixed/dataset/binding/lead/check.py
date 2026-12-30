"""Artificial release, assignment, counter and privacy controls. No paths or I/O."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json


def require(ok, code):
    if not ok:
        raise AssertionError(code)


def encode(x):
    return (json.dumps(x, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False)+"\n").encode("ascii")


def rebuild(src):
    # Re-seal the changed ledger so rejection cannot be attributed to a stale hash.
    research, obs, d = src
    files = {"Research.json": encode(research), "Observations.json": encode(obs)}
    prior = sha256(files["Research.json"]).hexdigest()
    for i in range(3):
        hi = 4*i+4
        stop = d["halt"]
        if stop and stop["position"] > hi:
            stop = None
        block = dict(cycles=obs["cycles"][4*i:hi], previous=prior, halt=stop,
                     requests=[r for r in d["requests"] if hi-4 < r["position"] <= hi])
        raw = encode(block)
        files[f"Round{i+1}.json"] = raw
        prior = sha256(raw).hexdigest()
    files["Detail.json"] = encode(dict(d, terminal=prior))
    return files


def check(audit, fixture):
    files, release = fixture()
    src = tuple(json.loads(files[n]) for n in ("Research.json", "Observations.json", "Detail.json"))
    require(rebuild(src) == files, "fixture")
    seals = {k:sha256(v).hexdigest() for k,v in files.items()}
    stats = Counter()
    marker = "synthetic_private_marker"

    def case(data, key, accept=False, *, pre=release, anchors=None, complete=True):
        packet = rebuild(data)
        out = audit(packet, pre, seals=anchors)
        require(out["ok"] is accept and bool(out["errors"]) is not accept and marker not in json.dumps(out), key)
        if accept:
            require(out["complete"] is complete, key)
        else:
            require(out.keys() == {"ok", "errors", "complete", "seals_verified"} and
                    not out["seals_verified"] and out["complete"] is False, key)
        stats[key] += 1
        return out

    base = case(src, "accepted", True, anchors=seals)
    require(base["counts"]["votes"] == 144 and base["counts"]["diagnostics"] == 12, "votes")
    x, pre = deepcopy(src), deepcopy(release)
    for target in (x[0], pre):
        target.update(code="4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
                      plan="5bcb148fc0e7284ae4335fabe14f2c92fae6b748d6702473c566b28a19bf1c7d")
    case(x, "accepted", True, pre=pre)
    case(x, "bad_registration")
    x = deepcopy(src)
    x[1]["cycles"][1]["screen_us"] = x[1]["cycles"][0]["screen_us"]
    case(x, "bad_binding")
    for path, value in [(("profile","authorized"),True), (("profile","mode"),marker),
                        (("profile","connected"),True), (("profile","positions"),[marker]),
                        (("synthetic_sizing","capital"),8), (("synthetic_sizing","cash"),8.),
                        (("synthetic_sizing","capital_exact"),"8"), (("network_retries",),False),
                        (("scheduled",),list("A"*12)), (("pins","discover"),"0"*64),
                        (("readers","protocol/Protocol.md"),"0"*64), (("trial",),"0"*64),
                        (("plan",),marker), (("code",),marker), (("prior_last_scan",),17768),
                        (("first",),True), ((marker,),1)]:
        x, pre = deepcopy(src), deepcopy(release)
        for obj in (x[0], pre):
            if len(path) == 2:
                obj = obj[path[0]]
            obj[path[-1]] = value
        case(x, "bad_manifest", pre=pre)
    for key in ("code", "plan", "start_us", "sealed_us", "until_us"):
        x = deepcopy(src)
        x[0][key] = "e"*64 if key in ("code", "plan") else x[0][key]+1
        case(x, "bad_registration")

    def fields(x):
        c, d = x[1]["cycles"][0], x[2]
        row, dt = c["rows"][0], d["details"][0]
        return dict(observations=x[1], cycle=c, row=row, attempt=row["attempt"], detail=d,
                    dispatch=d["requests"][1], record=dt, measures=dt["measures"],
                    entry=dt["measures"]["entry"], sale=dt["measures"]["sale"],
                    counts=d["counts"], statuses=d["statuses"], guard=d["guard"], problems=d["problems"])
    for name in fields(src):
        x = deepcopy(src)
        fields(x)[name][marker] = 1
        case(x, "prohibited_key")
    for name, key, value in (
            ("row","coin",True), ("row","pool",2), ("row","selected",1), ("row","started",True),
            ("row","slot",True), ("row","preflight",1), ("row","amount",760000),
            ("attempt","method","build"), ("attempt","bps",75), ("attempt","amount",750001),
            ("attempt","reason",marker), ("attempt","event",marker), ("attempt","exact_lot",1),
            ("attempt","minimum",1), ("attempt","checks_ok",False),
            ("detail","authorization",0), ("detail","scope",marker), ("cycle","screen_us",1),
            ("record","position",True), ("record","slot",2), ("record","dispatches",True),
            ("record","entry_bps",True), ("record","sale_bps",76), ("record","entry_bps",0),
            ("dispatch","kind",marker), ("dispatch","slot",0), ("dispatch","ns",1),
            ("entry","amount",750001), ("entry","nominal",2**64), ("entry","minimum",1),
            ("sale","amount",1), ("sale","nominal",0), ("sale","receipt_ns",False),
            ("counts","price",11), ("counts","listing",25), ("statuses","entry_200",13),
            ("statuses","entry_200",11), ("statuses","price_200",11), ("statuses","entry_999",1),
            ("statuses","price_transport",1), ("statuses","entry_20",1), ("statuses","macro_200",True),
            ("problems","mint_date_future",13), ("problems","price_date_invalid",False),
            ("problems","price_date_invalid",1), ("problems","mint_date_invalid",1),
            ("problems","sale_date_invalid",1), ("problems","entry_network",1), ("guard","headers",0)):
        x = deepcopy(src)
        fields(x)[name][key] = value
        case(x, "bad_binding")
    for key in ("entry_bps", "sale_bps"):
        x = deepcopy(src)
        x[2]["details"][1][key] = 74
        case(x, "bad_build_bps")
    for key in ("recent_sale", "report", "safety", "rate", "migration", "mint"):
        x = deepcopy(src)
        x[2]["diagnostics"][0]["flags"][key] = False
        case(x, "bad_assignment")
    x = deepcopy(src)
    x[2]["diagnostics"][0]["flags"]["usd_mark"] = False
    case(x, "accepted", True)
    for role in ("WHALE_TRACKER", "DEV_WATCHER", "X_SENTIMENT", "TG_SCANNER", "VOLUME_ANALYST"):
        x = deepcopy(src)
        x[2]["diagnostics"][0]["votes"][role] = True
        x[2]["diagnostics"][0]["yes"] = 1
        case(x, "unavailable_vote")
    x = deepcopy(src)
    x[2]["statuses"]["listing_200"] -= 1
    case(x, "accepted", True, complete=False)
    x[2]["statuses"]["listing_transport"] = 1
    case(x, "bad_binding")
    x[2]["problems"]["listing_timeout"] = 1
    case(x, "accepted", True)
    # Exactly preserving a legal YES count cannot authenticate the original voter.
    originals = None
    for name in ("MIGRATION", "LIQUIDITY_WARDEN"):
        x = deepcopy(src)
        ballot = x[2]["diagnostics"][0]
        ballot["votes"][name] = True
        ballot["yes"] = 1
        ok = case(x, "accepted", True)
        require(ok["counts"]["affirmative_votes"] == 1, "vote_total")
        if originals:
            require(originals["Round3.json"] == ok["sha256"]["Round3.json"]
                    and originals["Detail.json"] != ok["sha256"]["Detail.json"], "custody_scope")
            case(x, "stale_ballot", anchors=originals)
        originals = ok["sha256"]

    def truncate_calls(x, n):
        d = x[2]
        for _ in range(n):
            kind = d["requests"].pop()["kind"]
            d["counts"][kind] -= 1
            d["statuses"][kind+"_200"] -= 1
    for count, event, reason in ((1,"entry_refused","entry_bridge_both3"),
                                  (2,"sale_refused","exit_candidate_bad_bps"),
                                  (0,"invalid","reader_error"), (2,"timeout","timeout")):
        x = deepcopy(src)
        row, d = x[1]["cycles"][-1]["rows"][0], x[2]
        row["attempt"] = dict(method="order", bps=74, amount=750000, event=event, reason=reason)
        rec = d["details"][-1]
        rec.update(dispatches=count, measures=None)
        del rec["entry_bps"], rec["sale_bps"]
        truncate_calls(x, 2-count)
        case(x, "accepted", True)
        for bad in (marker, "exit_bridge_both3" if count < 2 else "entry_candidate_bad_bps"):
            changed = deepcopy(x)
            changed[1]["cycles"][-1]["rows"][0]["attempt"]["reason"] = bad
            case(changed, "bad_refusal")
    x = deepcopy(src)
    truncate_calls(x, 2)
    row, d = x[1]["cycles"][-1]["rows"][0], x[2]
    row.update(preflight=None, attempt=None)
    d["details"][-1] = dict(position=12, slot=1, dispatches=0, measures=None)
    d["diagnostics"][-1]["reason"] = "preflight_unknown"
    case(x, "accepted", True, complete=False)
    row["preflight"] = False
    d["diagnostics"][-1]["reason"] = "common_preflight"
    case(x, "accepted", True)
    for suffix in ("date_future", "date_invalid"):
        problem = deepcopy(x)
        problem[2]["problems"].update({"price_"+suffix:1, "mint_"+suffix:1})
        problem[2]["guard"].update(malformed=1, headers=1)
        result = problem[2]["diagnostics"][-1]
        result["reason"] = "rate_missing"
        result["flags"].update(rate=False, migration=False, recent_sale=False, macro=False, tape_checked=False)
        result.update(macro_observed=False)
        case(problem, "accepted", True)
    for size, target in ((500000,400000),(1000000,800000)):
        row["amount"] = size
        d["diagnostics"][-1]["target_8"] = target
        if size == 500000:
            case(x, "accepted", True)
        else:
            case(x, "unavailable_size")
    row["amount"] = 750000
    d["diagnostics"][-1]["target_8"] = 600000
    truncate_calls(x, 1)
    row.update(coin=1, pool=1, preflight=None)
    d["diagnostics"][-1].update(reason="repeat", flags={}, macro_observed=False)
    case(x, "accepted", True)
    d["details"].pop()
    d["diagnostics"].pop()
    c = x[1]["cycles"][-1]
    c.update(rows=[])
    h = d["screens"][-1]["health"]
    h.update(ranked=0, selected=0, slots="", state="empty")
    case(x, "accepted", True)
    c.update(rows=None, screen_us=None, review_us=None)
    h.update(state="unknown", invalid=1)
    d.update(halt=dict(position=12, reason="unknown_screen"))
    case(x, "accepted", True, complete=False)
    # Refused original rank is distinct from a replacement assigned to slot one.
    h.update(state="partial", ranked=2, selected=1, slots="2", leads=2, priced=2)
    row.update(coin=12, pool=12, slot=2)
    d["halt"]["reason"] = "unknown_original_rank"
    d["screens"][-1].update(unresolved_slots=[1], unassigned_observations=[row])
    keep = case(x, "accepted", True, complete=False)
    require(keep["counts"]["held_rows"] == 1 and keep["counts"]["original_rows"] == 11, "held")
    row["coin"] = 13
    case(x, "bad_binding")
    return dict(sorted(stats.items()))
