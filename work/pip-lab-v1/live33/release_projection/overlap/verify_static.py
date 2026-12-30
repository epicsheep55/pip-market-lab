"""Offline comparison of public trial artifacts. No application code is executed."""
import ast
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2] / "operator"
SERVER = "2c02a8e050b4a10fd824c50569b0397421badf42a6b4ecdc4eb710ecf21507db"
JS = ("1c69a2ec35495daf25c3835401976fdb05fc770be81417dcb9b35efc2ef57391",
      "ff309dcc6977b63a6fc20cbf8b740d7e85930ad53d7aedd3a7222ce81ed537b8")
HEALTH = ("884c5a65f35f194ef762d41f5e0d46850ca1688e39bb451aeae2cdc9137d0dbb",
          "d63f2c29c108fd6d3cfb2343d9e1223128ece78a7f0092afc4f9beb99b9b6c10")


def verify():
    sizes = {}
    for version, i in (("trial01", 0), ("trial02", 1), ("staged", 1)):
        root = ROOT / version
        server = (root / "dashboard/server.py").read_bytes()
        if sha256(server).hexdigest() != SERVER:
            raise ValueError(version + " server changed")
        tree = ast.parse(server)
        assets, = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                   and getattr(n.targets[0], "id", "") == "ASSETS"]
        name, mime = assets["/app.js"]
        if (name, mime) != ("app.js", "text/javascript; charset=utf-8"):
            raise ValueError(version + " route changed")
        handler, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "do_GET"]
        if "body = (WEB / name).read_bytes()" not in ast.unparse(handler):
            raise ValueError(version + " per-request read changed")
        js = (root / "dashboard/web/app.js").read_bytes()
        health = (root / "core/health.py").read_bytes()
        if (sha256(js).hexdigest(), sha256(health).hexdigest()) != (JS[i], HEALTH[i]):
            raise ValueError(version + " frontend or health source changed")
        sizes[version] = len(js)
    return sizes


if __name__ == "__main__":
    print(verify())
