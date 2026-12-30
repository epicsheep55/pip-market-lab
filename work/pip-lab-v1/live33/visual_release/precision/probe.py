"""Offline trial01 asset and cache probe. No server process, browser or socket."""
import ast
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

dashboard = Path(__file__).resolve().parents[2] / "operator/trial01/dashboard"
web = dashboard / "web"
expected = {
    "server.py": "2c02a8e050b4a10fd824c50569b0397421badf42a6b4ecdc4eb710ecf21507db",
    "web/app.js": "1c69a2ec35495daf25c3835401976fdb05fc770be81417dcb9b35efc2ef57391",
    "web/index.html": "04baaa632e205b772b730f3004f6fc26dab5ee706d248714d9f9a84be55a4044",
    "web/app.css": "3c54fd49c1f84ba1c134bc1be6c3bf8cef1713d08a0f7db43508fd39b2214c8f",
    "web/decision_review.js": "87d0e300375c857475fca35dc90102da3e1e319ec16d7090a2119867e9f51340",
    "web/decision_review.css": "d09f7eb996a9ec607258ca9b3e73609fff5a29263cde19498d40500519b591af",
    "web/markets.html": "d523b158b7590545d3f864ef789fc9e65477d8bae54c4ad384523c9799cf014b",
    "web/markets.js": "b75ee942bbad9ca6b8f37b92e5b9cdae8af7ef42ec4a8d0473a89d92ac8ac4eb",
}
for name, digest in expected.items():
    assert hashlib.sha256((dashboard / name).read_bytes()).hexdigest() == digest, name

# Execute only the request method and two literal constants. State is an inert marker.
tree = ast.parse((dashboard / "server.py").read_text(encoding="utf-8-sig"))
body = [n for n in tree.body if isinstance(n, ast.Assign) and
        isinstance(n.targets[0], ast.Name) and n.targets[0].id in {"ASSETS", "CSP"}]
body += [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "do_GET"]
assert len(body) == 3
scope = dict(urlsplit=urlsplit, WEB=web, snapshot=lambda _: {"synthetic": True},
             encode=json.dumps, state=None)
exec(compile(ast.Module(body, type_ignores=[]), "trial01/GET", "exec"), scope)


def get(path):
    headers, codes, stream = {}, [], io.BytesIO()
    request = SimpleNamespace(path=path, server=SimpleNamespace(server_port=8765),
                              headers={"Host":"localhost:8765"}, send_response=codes.append,
                              send_header=headers.__setitem__, end_headers=lambda:None, wfile=stream)
    scope["do_GET"](request)
    assert codes == [200] and headers["Cache-Control"] == "no-store"
    assert int(headers["Content-Length"]) == len(stream.getvalue())
    assert not {"ETag", "Last-Modified", "Expires"}.intersection(headers)
    return stream.getvalue()


assert get("/") == get("/markets") == (web/"markets.html").read_bytes()
html = get("/wallet").decode()
assert html.index('src="/decision_review.js"') < html.index('src="/app.js"')
assert get("/wallet?version=demo") == (web/"index.html").read_bytes()
assert get("/app.js?v=demo") == get("/app.js") == (web/"app.js").read_bytes()
assert json.loads(get("/api/status")) == {"synthetic":True}
for asset in ("app.css", "decision_review.css", "decision_review.js"):
    assert '"/'+asset+'"' in html and get("/"+asset) == (web/asset).read_bytes()
app = (web/"app.js").read_text(encoding="utf-8")
for fragment in ("cache:'no-store'", "getJSON('status')", "refresh()},2500",
                 "updateHealth()},1000", "visibilitychange", "Current validity unknown."):
    assert fragment in app
for source in (*web.glob("*.js"), *web.glob("*.html")):
    assert not any(s in source.read_text(encoding="utf-8") for s in
                   ("serviceWorker", "CacheStorage", "caches.open(", "location.reload("))


class SyntheticAssets:
    def __truediv__(self, filename):
        assert filename == "app.js"
        return SimpleNamespace(read_bytes=lambda:self.value)


scope["WEB"] = virtual = SyntheticAssets()
virtual.value = b"first"
old = get("/app.js")
virtual.value = b"second"
assert old == b"first" and get("/app.js") == b"second"
print("Trial01 checks passed for eight hashes, status and asset headers, document references and per-request asset reads.")
