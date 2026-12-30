"""Freeze membership before scoring, and recheck the archived public market inputs."""
import hashlib
import io
import json
from pathlib import Path
import sys
import time
from zipfile import ZipFile

D = Path(__file__).resolve().parent
LAB = D.parents[1]
SIBLING = LAB.parent / "pip-eight-evidence/sibling-archive"
SOL = LAB.parent / "pip-leap/architecture/archive"
TAPE = LAB / "teams/tape/output"
ENG = LAB / "engine"
MOOD = LAB / "teams/mood/daily.csv"
COINS = ("BONK", "JUP", "ORCA", "PYTH", "RAY", "SOL", "WIF")
MONTHS = tuple(f"{y}-{m:02}" for y in (2025, 2026) for m in range(1, 13) if (y, m) < (2026, 12))
PINS = {
    "engine/rules.py": "6d8314d1b7bcbfb34fd4658a5fca42102b1a0c07b72c6f2263bf27db5183622e",
    "engine/sim.py": "af0d9e1b74ff1176ac8db60feec80e2b5360134c3eb1351d44a373883af1b450",
    "engine/tape.py": "1b1122d5d4287793dc341b3430086327f4fd38416b212b01c8c8fd7d467934fe",
    "engine/features.py": "6e360d88f3fe7d0dfe362a0e4de54e190db83e815df30a85ceda7d3731337e64",
    "teams/mood/daily.csv": "2b1b7d02e00a65ba6b7e93dc11dca41a8846346e8cc771c0e15b6f7ed24b6b7e",
    "teams/tape/output/SHA256SUMS": "8e63ef878179268396c72e61ae97e373652b64176ada8c45e2be74d7353555ce",
}
LOCK = D / "frozen.json"


def need(test, reason):
    if not test:
        raise ValueError(reason)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def read(p, cap=3_000_000):
    need(p == p.resolve() and p.is_file() and 0 < p.stat().st_size <= cap, p.name)
    return p.read_bytes()


def pinned():
    for k, v in PINS.items():
        need(sha(read(LAB / k)) == v, k)
    checks = {name: value for value, name in (ln.split() for ln in read(TAPE/"SHA256SUMS").decode().splitlines())}
    need(set(checks) == {c+"USDC.csv.gz" for c in COINS} | {"quality.csv.gz","sources.csv","summary.json"}, "native tape inventory")
    for k, v in checks.items():
        need(sha(read(TAPE / k)) == v, k)
    return checks


def membership():
    for c in COINS:
        for month in MONTHS:
            step = 3600 if c == "SOL" else 300
            name = f"{c}USDT-{'1h' if step==3600 else '5m'}-{month}.zip"
            yield c, month, step, (SOL if c == "SOL" else SIBLING) / name


def verified(p):
    raw = read(p, 800_000)
    side = read(p.with_suffix(".zip.CHECKSUM"), 250)
    need(side.decode("ascii").split() == [sha(raw), p.name], p.name)
    with ZipFile(io.BytesIO(raw)) as z:
        need(z.namelist() == [p.stem+".csv"] and 0 < z.infolist()[0].file_size <= 3_000_000, "member")
    return raw, [sha(raw), sha(side)]


def spec():
    native = pinned()
    hashes = {p.name:verified(p)[1] for c, m, step, p in membership()}
    need(len(hashes)==161 and len(MONTHS)==23, "archive membership")
    return dict(coins=list(COINS), start="2025-01-01", first="2025-01-08",
                phases=["2025-12", "2026-06", "2026-12"], prior_hours=168, stride=6,
                rules=PINS, native=native, sources=hashes, plan=sha(read(D/"Plan.md")),
                inventory_code=sha(read(D/"inputs.py")))


def check(pin):
    obj = read(LOCK)
    need(sha(obj) == pin, "study seal")
    frozen = json.loads(obj)
    need(spec() == frozen["spec"], "design or input changed")
    return frozen["spec"]


if __name__ == "__main__":
    need(sys.argv[1:] == ["freeze"] and not LOCK.exists(), "already frozen")
    z = dict(at=time.time(), spec=spec())
    with LOCK.open("xb") as f:
        f.write((json.dumps(z, indent=1, sort_keys=True)+"\n").encode())
    print(sha(read(LOCK)))
