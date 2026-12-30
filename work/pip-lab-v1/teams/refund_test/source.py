"""Read only the enumerated public source text. Never import the program."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[3] / "outputs"
RELEASE = OUT / "Pip-Markets" / "Reliability"
ROOT = OUT / "crypto_consensus"
SOURCES = {
    "Scope.md": "0b05574c78d5a9e0ac505796c1857b4fe4cb9bc3351b97429c0271e7d936c851",
    "../fee_tests/README.md": "39d94ba0b96e90cfb6a8964b6784b760e750b446073c03d7bcde19b647d197c6",
    "../../../../outputs/Pip-Leap/Costs/Notes.md": "2c471216d3a59cf1fbea66c524d546c45ea68b18ec034ec40fa9675a2f046d61",
    "../../../../outputs/Pip-Markets/Reliability/Checks.json":
        "dafd16a901c12e3c29fcd9c993a2423b0349a6a565a8e96a221b1cf2e9f2cc4d",
}
# Documented public files only. Match each selected source line and full-file hash.
ANCHORS = {
    "README.md": {107:"$0.40 minimum and $0.80 ceiling"},
    "docs/DESIGN.md": {110:"Pip never assumes",112:"matching the expected owner",126:"reserves both costs"},
    "docs/OPERATIONS.md": {70:"Net balance"},
    "main.py": {25:"WALLET_COMMANDS =",247:"cmd in WALLET_COMMANDS"},
    "agents/trade.py": {27:'"0.05"',29:'"0.075"',31:'"0.10"',34:"ROUND_DOWN"},
    "core/limits.py": {46:"ROUND_CEILING",47:"ROUND_DOWN",50:"Limits(BALANCE, Decimal(0)"},
    "live/tokens.py": {29:"SPL_SIZE = 165",50:"if mint in (USDC, WSOL)",55:"ATA_2022_SIZE"},
    "live/exchange.py": {24:"SLIPPAGE = 75",88:"reserve = sum",138:'"wrapAndUnwrapSol": "false"',
                         152:"parse_build(",199:"forward.setup",250:"_check_return_accounts(",
                         260:"await preflight",265:"prepared.fee, prepared.rent"},
    "live/routes.py": {143:"Only idempotent ATA creation allowed",155:'payload.get("cleanupInstruction") is None',
                       156:'"otherInstructions", []) == []',281:"Closing a Pump account is not allowed",
                       371:"_prepare(payload)",382:"_setup(payload"},
    "live/preflight.py": {32:"FEE_CAP = 50_000",33:"RENT_CAP = 5_000_000",143:"token.close_authority is None",
                         156:"token.is_native + token.amount",188:"ix == _create(",
                         209:"*route.setup, route.swap",293:"created.add(mint)",303:"_u(sum(",
                         328:"sol - rent - cost",337:"expected == lamports",339:"deltas.get(WSOL, 0) == 0"},
    "live/admission.py": {186:"FEE_CAP + RENT_CAP",271:"limits.mode == BALANCE",274:"rent=reservation",
                          337:'D(".97")',338:'D("1.03")',345:"0 <= rent <= RENT_CAP",
                          373:"3 * FEE_CAP * count",386:"cost = debit + (fee + rent)",
                          393:'debit * D(".95")',396:'D(".97")',398:'cost * D(".85")'},
    "live/rpc.py": {145:'info["owner"] == owner',146:"account != ata(",149:'info.get("closeAuthority") is None',
                    153:"mint not in tokens",230:"before[i] == 0",231:"after[i] == 0",
                    232:"native = after[0] - before[0]",398:'"commitment": "finalized"'},
    "live/orders.py": {127:'"rent": p.rent',172:"receipt is None",194:'receipt["lamports_delta"] == -receipt["fee"]',
                       207:'== -pending["fee"] - pending["rent"]',210:"book.apply(",213:"archive_receipt("},
    "live/ledger.py": {99:"rent = -native - fee",118:'rent == _integer(pending["rent"]',
                       148:"sol_delta_lamports=",150:"rent_debit_lamports=",152:"book_exit_pnl_usd="},
    "live/session.py": {191:'balances["lamports"] - view["lamports"]',450:"if self.journal.pending:",
                        489:"checked.prepared.rent <= reserve",495:"checked.prepared.fee + checked.prepared.rent",
                        504:"Explicit local authorization required",559:"both risk approvals"},
    "live/book.py": {23:"300, 3",94:'lot["basis"]',103:'cost * D(".85")',107:'cost * D("1.2")',
                     115:"action in STOPS",124:"reserve + sum(",147:"total * 10",167:"equity + debits",
                     431:'_uint(row.get("raw"))',465:"_track_outflow",466:'lamports=min(lamports, s["lamports"])',
                     517:'target <= s["gas_allowance"]',522:"ROUND_CEILING",527:"_equity(s) <= before",
                     548:'now >= s["cooldown"]',594:"if action in STOPS:",601:"net * lot",629:"- fee_usd",
                     659:'signature in s["receipts"]',673:"rent = -native - fee",
                     689:'"basis": str(amount - sol_delta)',699:'-rent <= lot["rent"] and -units == lot["raw"]',
                     703:"pnl = amount + sol_delta",707:'lot["rent"] += rent',715:'del s["lots"][mint]',
                     716:"now + COOLDOWN"}
}


def check():
    for file,digest in SOURCES.items():
        assert sha256((HERE/file).read_bytes()).hexdigest() == digest, file
    checks = json.loads((RELEASE/"Checks.json").read_bytes())
    raw = (RELEASE/"Source-files.json").read_bytes()
    assert sha256(raw).hexdigest() == checks["manifest"]
    reference = json.loads(raw)
    verified = {}
    for file,anchors in ANCHORS.items():
        raw = (ROOT/file).read_bytes()
        digest = sha256(raw).hexdigest()
        assert digest == reference[file], file
        code = raw.decode("utf-8-sig")
        lines = code.splitlines()
        for n,part in anchors.items():
            assert part in lines[n-1], (file,n)
        if file=="main.py":
            node, = [s for s in ast.parse(code).body if isinstance(s,ast.Assign)
                     and getattr(s.targets[0],"id",None)=="WALLET_COMMANDS"]
            names = ast.literal_eval(node.value)
            assert len(names)==11 and not any(
                any(label in n for label in ("close","refund","reclaim")) for n in names)
        verified[file] = dict(sha256=digest,lines=sorted(anchors))
    return dict(frozen=SOURCES, scope="Static source statements and release hashes only",
                release_utc=checks["installed_utc"],manifest_sha256=checks["manifest"],
                files=verified, file_count=len(verified), anchor_count=sum(map(len,ANCHORS.values())))


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise SystemExit("Use Python 3.12 with assertions")
    result = check()
    evidence = (json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    path = HERE/"source.json"
    if sys.argv[1:] == ["--write"] and not path.exists():
        with path.open("xb") as handle:
            handle.write(evidence)
    assert evidence == path.read_bytes()
    print(f"Verified {result['file_count']} public release files and {result['anchor_count']} source lines.")
