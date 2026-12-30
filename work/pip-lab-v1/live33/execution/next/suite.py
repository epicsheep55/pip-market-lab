"""Run the proposed test class against the isolated _request definition.

No app imports or transport dependencies. Independent synthetic URL parsing is
only a stand-in for parsing the fixed public endpoints in the tests.
"""
from __future__ import annotations
import ast
import asyncio
from decimal import Decimal
from email.utils import parsedate_to_datetime
from hashlib import sha256
import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from weakref import WeakKeyDictionary
import unittest

HERE = Path(__file__).resolve().parent
BEFORE = HERE.parents[2]/"progress50/steps/screen/before/data/market_checks.py"
AFTER = HERE/"data/market_checks.py"
TEST = HERE/"tests/test_response_age.py"


def isolated(path):
    raw=path.read_bytes()
    assert sha256(raw).hexdigest() == {
        BEFORE:"7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
        AFTER:"65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24"}[path]
    def parse(url):
        parts=urlsplit(url)
        return SimpleNamespace(scheme=parts.scheme,host=parts.hostname,userinfo=parts.username,fragment=parts.fragment)
    class Error(Exception):
        pass
    env=SimpleNamespace(httpx=SimpleNamespace(URL=parse,HTTPError=Error,InvalidURL=Error),
                        parsedate_to_datetime=parsedate_to_datetime,json=json,Decimal=Decimal,
                        asyncio=asyncio,time=None,_COOL=WeakKeyDictionary())
    names={"SOLANA","PRICE","QUOTE","Unavailable","_unique","_request","_LIMIT"}
    take=[]
    for node in ast.parse(raw).body:
        name=node.targets[0].id if isinstance(node,ast.Assign) else getattr(node,"name",None)
        if name in names:
            take.append(node)
    assert len(take)==len(names)
    exec(compile(ast.Module(take,[]),str(path),"exec"),vars(env))
    return env


def suite(path):
    tree=ast.parse(TEST.read_bytes())
    target,=[n for n in tree.body if isinstance(n,ast.ImportFrom) and n.module=="data"]
    assert ast.unparse(target)=="from data import market_checks as market"
    tree.body.remove(target)
    env={"market":isolated(path),"__name__":"offline_test"}
    exec(compile(tree,str(TEST),"exec"),env)
    tests=unittest.defaultTestLoader.loadTestsFromTestCase(env["ResponseAge"])
    result=unittest.TextTestRunner(stream=io.StringIO(),verbosity=0).run(tests)
    return result


def check():
    old=suite(BEFORE)
    new=suite(AFTER)
    assert old.testsRun == new.testsRun == 4
    assert len(old.failures) >= 10 and not old.errors
    assert new.wasSuccessful(),[name.id() for name,_ in new.failures+new.errors]
    return dict(methods=4, originally_failing_conditions=len(old.failures), candidate_failures=0,
                candidate_errors=0, requests_sent=0)


if __name__=="__main__":
    print(json.dumps(check()))
