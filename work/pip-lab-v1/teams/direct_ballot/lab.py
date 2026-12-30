"""PIP-83, isolated ballot and read-only parser fragments. No application imports."""
from __future__ import annotations

import ast
import asyncio
import base64
from collections import defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import struct
import sys
from types import ModuleType, SimpleNamespace
from typing import NamedTuple
from weakref import WeakKeyDictionary

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "sol_notice/v5/scratch"
PINS = {}
ATTEMPTS = []


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def guard(event, args):
    if (event in ("subprocess.Popen", "os.system", "socket.connect", "socket.bind",
                  "socket.sendto", "socket.getaddrinfo", "socket.gethostbyname")
            or event == "import" and (args[0] == "main" or args[0].startswith("live."))):
        ATTEMPTS.append(event)
        raise RuntimeError("offline fixture isolation")


def read(path):
    f = BASE / path
    require(f.resolve() == f and f.suffix == ".py" and f.is_relative_to(BASE), "staged sources only")
    code = f.read_bytes()
    pin = sha256(code).hexdigest()
    require(PINS.setdefault(path, pin) == pin, "staged source changed")
    return code


def compile_part(name, selected="", **env):
    """Make only the selected definitions available. Entire modules are restricted to pure voters/types."""
    path = name.replace(".", "/") + ".py"
    tree = ast.parse(read(path))
    if selected:
        parts, keys = [], set(selected.split())
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in keys:
                parts.append(node)
                keys.remove(node.name)
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in keys:
                    parts.append(node)
                    keys.remove(node.targets[0].id)
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id in keys:
                parts.append(node)
                keys.remove(node.target.id)
            if isinstance(node, ast.ClassDef):
                for member in node.body:
                    if isinstance(member, ast.AsyncFunctionDef) and member.name in keys:
                        parts.append(member)
                        keys.remove(member.name)
        require(not keys, "unknown definitions " + str(sorted(keys)))
        tree.body = parts
    else:
        require(name in {"core.models", "core.limits", "core.voting_engine", "live.tokens",
                         "agents.common", "agents.proof", "agents.risk", "agents.strength",
                         "agents.market", "agents.trade", "agents.registry", "data.volume_windows",
                         "data.public_links"}, "entire module not permitted")
    m = ModuleType(name)
    sys.modules[name] = m
    if selected:
        m.__dict__.update(asyncio=asyncio, base64=base64, dataclass=dataclass, datetime=datetime,
                          Decimal=Decimal, defaultdict=defaultdict, field=field, Fraction=Fraction,
                          json=json, math=math, NamedTuple=NamedTuple, re=re, replace=replace, struct=struct,
                          time=CLOCK, WeakKeyDictionary=WeakKeyDictionary)
    m.__dict__.update(env)
    exec(compile(tree, "<copied " + path + ">", "exec"), m.__dict__)
    return m


def fp(x):
    return sha256(json.dumps(x, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


T = 1_800_000_000
CLOCK = SimpleNamespace(now=T, time=lambda: CLOCK.now, monotonic=lambda: 1000.)


def load():
    require(sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12), "requires Python 3.12 -I -B -S")
    sys.addaudithook(guard)
    # Never add any staged source directory to the import path.
    sys.path.append(str(Path(sys.executable).parent.parent / "Lib/site-packages"))
    from solders.pubkey import Pubkey
    from solders.sysvar import CLOCK as BANK_CLOCK
    from solders.signature import Signature
    from solders.token.associated import get_associated_token_address as ata
    from solders.token.state import Mint, TokenAccount, TokenAccountState
    for name in ("agents", "core", "live", "data"):
        sys.modules[name] = ModuleType(name)
    model = compile_part("core.models")
    limits = compile_part("core.limits")
    common = compile_part("agents.common")
    proof = compile_part("agents.proof")
    risk = compile_part("agents.risk")
    strength = compile_part("agents.strength")
    market = compile_part("agents.market")
    trade = compile_part("agents.trade")
    roster = compile_part("agents.registry")
    vote = compile_part("core.voting_engine")
    vol = compile_part("data.volume_windows")
    links = compile_part("data.public_links")
    tok = compile_part("live.tokens")
    base = dict(Candidate=model.Candidate, MAX_AGE=model.MAX_AGE, WSOL=tok.WSOL, USDC=tok.USDC,
                TOKEN_PROGRAM=tok.TOKEN_PROGRAM, TOKEN_2022=tok.TOKEN_2022, number=common.number,
                fresh=common.fresh, Pubkey=Pubkey)
    blocked_os = SimpleNamespace(urandom=lambda n: bytes(n), getenv=lambda *_: "")
    checks = compile_part("data.market_checks", "Unavailable mint_address verify_mints _blocked LABELS",
                          **base, os=blocked_os, SOLANA=None, inspect_mint=tok.inspect_mint)
    mig = compile_part("data.migration",
                       "_PUMP _SWAP _CONFIG _SYSVAR _CURVE_DISC _POOL_DISC _CONFIG_DISC "
                       "_BUY_SELL_DISABLED _SOURCE MIGRATION_TTL _Rejected _pump_pool canonical_pump_address "
                       "_raw _reserve _snapshot enrich_migration",
                       **base, get_associated_token_address=ata, TokenAccount=TokenAccount,
                       TokenAccountState=TokenAccountState, CLOCK=BANK_CLOCK,
                       IMMUTABLE_OWNER=tok.IMMUTABLE_OWNER, SPL_SIZE=tok.SPL_SIZE, SOLANA=None,
                       inspect_mint=tok.inspect_mint, Unavailable=checks.Unavailable,
                       mint_address=checks.mint_address, os=blocked_os)
    feeds = compile_part("data.feeds",
                         "MINT SPL SPL_2022 _address _num _count _map _rows _PricedPool _priced_pool "
                         "_candidate _deepest_quotes _concentration _pool _contract_ok _audit _trend",
                         **base, token_links=links.token_links)
    fallback = compile_part("data.shrine", "_number _address _eligible", **base)
    page = compile_part("data.flow_continuity", "PAGE")
    tape = compile_part("data.evidence",
                        "ADDRESS DECIMAL_AMOUNT LARGE_SWAP_USD MAX_SWAPS _address _positive _same_fill "
                        "_trades _executed _flow_number _tape", **base, Signature=Signature, PAGE=page.PAGE,
                        WINDOW=vol.WINDOW)
    history = compile_part("core.market_history", "required evidence histories", **base, fingerprint=fp,
                           point=strength.point, History=strength.History, identity=strength.identity,
                           MARKET=strength.MARKET, ORIGINAL=strength.ORIGINAL, tally=vote.tally,
                           warning=strength.warning)
    preview = compile_part("data.route_preview", "eligible priced ImpactLimit", **base,
                           migration_problem=proof.migration_problem,
                           canonical_pump_address=mig.canonical_pump_address, Unavailable=checks.Unavailable)
    preview.placeholder = lambda: "in-memory-only"
    pair = compile_part("data.entry_quotes",
                        "_BATCH_SECONDS _Pace _PACING clear_quote check_preview_rate enrich_quotes", **base,
                        Plan=model.Plan, MAX_ENTRY=limits.MAX_ENTRY, MAX_SLIPPAGE_PCT=model.MAX_SLIPPAGE_PCT,
                        route_preview=preview, mint_address=checks.mint_address, Unavailable=checks.Unavailable)
    opportunity = compile_part("core.opportunities", "trigger", entry_signal=market.entry_signal)
    scanner = compile_part("core.pipeline", "market_session CHART_DEFERRED chart_blocks_entry _routes",
                           **base, MARKET=strength.MARKET, REQUIRED=strength.REQUIRED,
                           ENTRY_READY=market.ENTRY_READY, trigger=opportunity.trigger,
                           make_plan=trade.make_plan, rug_issues=risk.rug_issues, recent_sale=proof.recent_sale,
                           preview_market=preview.eligible, enrich_quotes=pair.enrich_quotes, clear_quote=pair.clear_quote,
                           fee_room=lambda *_: False)
    # Read-only scheduling and conditional source details, never executed.
    for path in ("data/public_context.py", "data/direct_pools.py", "data/jupiter_leads.py", "data/rpc.py",
                 "data/gecko_window.py", "data/creator.py", "data/grok.py"):
        read(path)
    return SimpleNamespace(**locals())
