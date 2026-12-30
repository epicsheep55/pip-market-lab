"""PIP-381. Static display paths only. Never execute a dashboard or open its data."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re

_DASH = Path(__file__).resolve().parents[3] / "steps/screen/strict/dashboard"
_HASHES = {
    "server.py": "8f49538ba196dc415c4ccfca05561a7e7208eb9c8abb54ed9f4d77273b6d74af",
    "health.py": "218b383814ee852b3bb0922158afa1de835d63c4200550e1ccecf277b0d07064",
    "spot_watch.py": "1a7d5d3a9af71969d3b7181077e6529e295e8e400ba74b9fb30aecd05186ef59",
    "web/markets.html": "d523b158b7590545d3f864ef789fc9e65477d8bae54c4ad384523c9799cf014b",
    "web/markets.js": "b75ee942bbad9ca6b8f37b92e5b9cdae8af7ef42ec4a8d0473a89d92ac8ac4eb",
    "web/index.html": "04baaa632e205b772b730f3004f6fc26dab5ee706d248714d9f9a84be55a4044",
    "web/app.js": "2c3a426b25c60bef87ed2ea158f7db88dfb07119bd2919e1e63471c81395cc67",
    "web/decision_review.js": "87d0e300375c857475fca35dc90102da3e1e319ec16d7090a2119867e9f51340",
}


def _source(name):
    path = _DASH / name
    if path.resolve(strict=True) != path:
        raise ValueError("redirected source")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != _HASHES[name]:
        raise ValueError("unreviewed source " + name)
    return raw.decode("utf-8")


def _value(tree, name):
    node, = [n.value for n in tree.body if type(n) is ast.Assign
             and ast.unparse(n.targets[0]) == name]
    return ast.literal_eval(node)


def check():
    if not __debug__:
        raise ValueError("assertions required")
    files = {k: _source(k) for k in _HASHES}
    server = ast.parse(files["server.py"])
    assets = _value(server, "ASSETS")
    functions = {n.name: ast.unparse(n) for n in server.body if type(n) is ast.FunctionDef}
    health = ast.parse(files["health.py"])
    market, app, review = [files["web/" + n + ".js"] for n in ("markets", "app", "decision_review")]
    assert all(assets[p][0] == "markets.html" for p in ("/", "/markets"))
    assert 'src="/markets.js"' in files["web/markets.html"]
    assert assets["/wallet"][0] == "index.html"
    assert all('src="/' + script + '.js"' in files["web/index.html"]
               for script in ("app", "decision_review"))
    routes = {}
    for branch in ast.walk(server):
        if type(branch) is ast.If and type(branch.test) is ast.Compare:
            expr = branch.test
            if ast.unparse(expr.left) == "path" and type(expr.ops[0]) is ast.Eq:
                endpoint = ast.literal_eval(expr.comparators[0])
                routes[endpoint] = " ".join(ast.unparse(s) for s in branch.body)
    assert "spot.body()" in routes["/api/teams"]
    assert "self.engine.review(spots, now, executor)" in files["spot_watch.py"]
    assert re.findall(r"fetch\('([^']+)'", market) == ["/api/teams"]
    assert "data.trading!==false||data.research!==true" in market
    assert "data.teams.flatMap(t=>t.rows||[])" in market
    assert "const active=r=>fresh()&&now()<=r.valid_until" in market
    assert "const flag=r=>active(r)&&r.passed" in market
    assert "decisionNote(body,r);" in market and "heading+' · No order'" in market
    assert all(k not in market for k in ("quote_coverage", "quote_status", "quote_check", "MACRO_CHIEF"))
    assert "_market(" in routes["/api/market"] and "('BTC', 'SOL')" in functions["_market"]
    assert "snapshot(state)" in routes["/api/status"] and "_status(" in functions["snapshot"]
    assert "_scan(value)" in functions["_status"] and "market_strategy(value) == market" in functions["_status"]
    assert "recent(state)" in routes["/api/decisions"] and "_scan(d)" in functions["recent"]
    assert "('buy', 'skip', 'approval')" in functions["recent"]
    assert "archive.rows()" in routes["/api/decisions"]
    assert "getJSON('status')" in app and "secondary('decisions',revisionId)" in app
    assert "historyRows=result.rows" in app and "statusData.scans||[]" in app
    assert _value(health, "COVERAGE")["quote"] == "Entry/exit"
    scan = functions["_scan"]
    assert all(s in scan for s in ("prefix + '_coverage'", "prefix + '_status'",
                                   "source_summary(row.get(key), COVERAGE[prefix])",
                                   "review_context(row)", "'agent vote confidence reason'"))
    assert '("market_context", "tg_public_status", "quote_check")' in files["health.py"]
    assert 'return "Details unavailable"' in files["health.py"]
    assert set(_value(server, "_SCAN").split()).isdisjoint(
        {"evidence", "quote_full", "entry_quote_raw", "return_quote_raw", "impact_pct"})
    assert "_public(ev, 'change_5m liquidity_usd volume_5m')" in functions["recent"]
    assert "if path['watches_only'] is False:" in scan and "project_cost(row)" in scan
    assert "textValue(row[src.key+'_status'])||(src.key==='quote'?textValue(row.quote_check):'')" in app
    assert "evidenceState(row[src.key+'_coverage'],detail||(current?sourceLine(src):''))" in app
    assert "if(value===true)return 'Complete'" in app
    assert "if(value===false||" in app and "return 'Missing evidence'" in app
    assert "return 'Not reported'" in app and "item.detail||'No additional source detail'" in app
    assert "row.votes.find(v=>v.agent===name)" in app
    assert "const text = votes.get(name).reason;" in review and "gateReason(text)" in review
    assert "return 'Veto reason unverified'" in review
    assert "Risk · Price impact above the cap" in review
    return {
        "checked_source_files": len(files),
        "spot_pages": ["/", "/markets"],
        "spot_endpoint": "/api/teams",
        "spot_active": "fresh snapshot and row before or at valid_until",
        "spot_scanner_quote_fields": False,
        "charts_only": "/api/market (BTC and SOL)",
        "decision_page": "/wallet",
        "scanner_paths": ["/api/status status.scans[]", "/api/decisions rows[]"],
        "shared_projection": "server.py _scan",
        "conditional_display_fields": ["quote_status", "quote_check", "quote_coverage", "votes[].reason"],
        "current_source_state_fallback": "source summary only when row details are absent",
        "state_fallbacks": ["Complete", "Missing evidence", "Not reported"],
        "absent_reason": "Veto reason unverified",
        "unfiltered_evidence_exposed": False,
        "meaning": "A status is display text. It cannot restore discarded quote fields or establish permission.",
        "placement": "Use the same scan projection or its decision renderer. Keep the spot list separate.",
        "live_data_read": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
