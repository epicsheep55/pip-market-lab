"""Offline source assertions and invented transport records. No HTTP or app imports."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
DATA = FIXED / "operator" / "trial02" / "data"
PINS = {
    "discover": (FIXED / "opportunity/discovery/discover.py", "97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c"),
    "safety": (FIXED / "execution/screen/public_safety.py", "ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9"),
    "feeds": (DATA / "feeds.py", "0d1c448dc3fc08cda11ae348a62c313fdb02c5df9d76a1cced68a4cbf4bfaf03"),
    "gecko": (DATA / "gecko_window.py", "86bfae8b02e56c2a64db14774d22202a8d0c5f168e285e620d0ac8f60871cab0"),
    "leads": (DATA / "discovery.py", "99f8231a9b95a6a28fb65c566d992a8312ab85fc2044f771068b0cf61b263d74"),
    "market": (DATA / "market_checks.py", "3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76"),
    "migration": (DATA / "migration.py", "fda17e49f6c5e224151e967cc180f585bc17a48fa2fafe5dd7473cd92d8b15a9"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def tree(path, pin):
    require(path.resolve() == path, "source scope")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == pin, "source changed " + path.name)
    return ast.parse(raw)


def function(module, name):
    fn, = [n for n in ast.walk(module) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
           and n.name == name]
    return fn


def assigned(node, key):
    value, = [n.value for n in ast.walk(node) if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == key]
    return value


def evaluate(expr, **scope):
    # Only reviewed f-strings, ID lists and request-body literals. No globals.
    allowed = dict(list=list, map=map, str=str, dict=dict)
    return eval(compile(ast.Expression(expr), "synthetic", "eval"), {"__builtins__": allowed}, scope)


def call(node, name):
    matched, = [n for n in ast.walk(node) if isinstance(n, ast.Call) and ast.unparse(n.func) == name]
    return matched


def methods(src):
    feeds, market = src["feeds"], src["market"]
    get = call(function(feeds, "_fetch"), "self.client.stream")
    require(ast.unparse(get) == "self.client.stream('GET', url, **options)", "feed GET")
    http = call(function(market, "_request"), "client.stream")
    options = {k.arg: ast.literal_eval(k.value) for k in http.keywords if k.arg}
    require(options == {"timeout": 4, "follow_redirects": False, "headers": {
        "Cache-Control": "no-cache", "Accept-Encoding": "identity"}}, "binding headers")
    hosts = {name: ast.literal_eval(assigned(src[module], name))
             for module, name in (("feeds", "DEX"), ("leads", "NETWORK"), ("feeds", "RUG"),
                                  ("market", "PRICE"), ("market", "SOLANA"))}
    require(hosts == dict(DEX="https://api.dexscreener.com",
                          NETWORK="https://api.geckoterminal.com/api/v2/networks/solana",
                          RUG="https://api.rugcheck.xyz/v1/tokens", PRICE="https://api.jup.ag/price/v3",
                          SOLANA="https://api.mainnet-beta.solana.com"), "host or base path")
    for name, kinds, prefix, suffix in (
        ("_discover", ("profiles", "boosts"), hosts["DEX"] + "/token-", "/latest/v1"),
        ("_gecko", ("new_pools", "trending_pools"), hosts["NETWORK"] + "/", "")):
        expr = call(function(feeds, name), "self._fetch").args[0]
        for kind in kinds:
            require(evaluate(expr, kind=kind, **hosts) == prefix + kind + suffix, name)
    mints = ["A", "B"]
    path = assigned(function(feeds, "_quotes"), "url")
    require(evaluate(path, mints=mints, **hosts) == hosts["DEX"] + "/tokens/v1/solana/A,B", "DEX path")
    report = function(feeds, "_risk_report")
    require(evaluate(assigned(report, "url"), c=NS(mint="A"), **hosts) == hosts["RUG"] + "/A/report",
            "report path")
    require("ConnectTimeout" in ast.unparse(report) and "recovery=True" in ast.unparse(report),
            "report retry")
    price = function(market, "usd_quotes")
    ids = evaluate(assigned(price, "ids"), WSOL="W", USDC="U", mints=mints)
    request = call(price, "_request")
    query, = [k.value for k in request.keywords if k.arg == "params"]
    require(ast.unparse(request.args[1]) == "'GET'" and ast.unparse(request.args[2]) == "PRICE"
            and evaluate(query, ids=ids) == {"ids": "W,U,A,B"}, "only ordered price IDs")
    safety = call(function(src["safety"], "screen"), "market_checks.screen")
    require({k.arg: ast.unparse(k.value) for k in safety.keywords} ==
            dict(cycle="position - 1", wallet_active="False", plan_quotes="True", include_inputs="True"),
            "nonquote screen")


def rpc(src):
    # Letters and labels stand in for already matched, canonical public keys.
    # No account addresses are produced, decoded or queried.
    mints = ["A", "B"]
    keys = ["clock", "curve_A", "pool_A", "configuration", "A", "spl_A", "ext_A", "quote_A"]
    plan = call(function(src["migration"], "enrich_migration"), "_snapshot")
    require(ast.unparse(plan.args[1]) ==
            "(CLOCK, curve, pool, _CONFIG, base, spl_vault, ext_vault, quote_vault)", "migration order")
    mint_fn = function(src["market"], "verify_mints")
    require(ast.unparse(assigned(mint_fn, "mints")) == "[c.mint for c in candidates]", "mint order")
    uid = "0123456789abcdef0123"
    denials = 0
    for fn, expected in ((mint_fn, mints), (function(src["migration"], "_snapshot"), keys)):
        require(ast.unparse(assigned(fn, "uid")) == "os.urandom(10).hex()", "ID format")
        req = call(fn, "_request")
        require(ast.unparse(req.args[1]) == "'POST'" and
                ast.unparse(req.args[2]) == "os.getenv('SOLANA_RPC_URL') or SOLANA" and
                {k.arg: ast.unparse(k.value) for k in req.keywords if k.arg} == dict(ttl="30", json="payload"),
                "fixed RPC")
        body = evaluate(assigned(fn, "payload"), uid=uid, mints=mints, keys=keys)

        def allowed(record):
            return type(record.get("id")) is str and bool(re.fullmatch("[0-9a-f]{20}", record["id"])) and (
                record == {"id": record["id"], "jsonrpc": "2.0", "method": "getMultipleAccounts",
                           "params": [expected, {"encoding": "base64", "commitment": "finalized"}]})

        require(allowed(body), "valid bound RPC")
        config = body["params"][1]
        for delta in (dict(id="bad"), dict(method="other"), dict(extra=0),
                      dict(params=[expected[::-1], config]), dict(params=[expected + ["other"], config]),
                      dict(params=[expected[:-1] + ["other"], config]),
                      dict(params=[expected, config | {"commitment": "processed"}])):
            require(not allowed(body | delta), "unauthorized payload")
            denials += 1
    return denials


def client_limit(src):
    # Simulate the native preliminary check without reading the process environment.
    scope = {"os": NS(environ={})}
    fn = function(src["safety"], "_public")
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "client predicate", "exec"), scope)
    client = NS(params={}, auth=None, follow_redirects=False, headers={}, cookies={"fixture": True},
                trust_env=True)
    require(scope["_public"](client), "ungated jar and ambient settings")
    client.follow_redirects = True
    require(not scope["_public"](client), "redirect flag")
    client.follow_redirects = False
    scope["os"].environ["SOLANA_RPC_URL"] = None
    require(not scope["_public"](client), "RPC override presence")


def verify():
    src = {name: tree(*item) for name, item in PINS.items()}
    methods(src)
    denied = rpc(src)
    client_limit(src)
    gather = ast.unparse(function(src["discover"], "collect"))
    require("mints[i:i + 30]" in gather and "groups.append(watch)" in gather, "separate watch")
    require("now - self._discovery_at < interval" in ast.unparse(function(src["gecko"], "discover")),
            "shared listing window")
    require(ast.literal_eval(assigned(src["leads"], "PER_SCAN")) == 30 and
            ast.literal_eval(assigned(src["feeds"], "WATCH_BATCH")) == 30, "batch limits")
    # One cold discovery slot, one regular reprice group and a complete
    # report + shared mint/mark checks + one migration. No quote endpoints.
    return dict(cold_no_leads=3, cold_one_reprice_group=4, cold_max=3 + (80+29)//30,
                later_loose_ceiling=3 + (110+29)//30 + 1,
                nonquote_screen_one_ready=4, nonquote_three_ready=8,
                cold_minimum_one_ready=8, report_recovery_cap=1,
                synthetic_rpc_denials=denied, preliminary_cookie_jar_passed=True, requests_made=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
