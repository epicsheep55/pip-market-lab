"""Replay synthetic checks in isolated child interpreters, with no live inputs."""
from hashlib import sha256
from pathlib import Path
import json, subprocess, sys

HERE=Path(__file__).resolve().parent
APP=HERE.parents[4]/"outputs/crypto_consensus"
OWNERS=("execution","cash_cap","stop_gap","lot_floor","exact_units","quote_guard",
        "fee_room","setup_cost","repeat_asset","critic")


def check():
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    assert sys.version_info[:2]==(3,12)
    pins={"data/feeds.py":"46861352a027baf4e3cc9ce306a3cdf8c3bccf65545288e64b8b97a51e8a1596",
          "data/migration.py":"fda17e49f6c5e224151e967cc180f585bc17a48fa2fafe5dd7473cd92d8b15a9"}
    for name,digest in pins.items():
        assert sha256((APP/name).read_bytes()).hexdigest()==digest
    rows=[]
    for who in OWNERS:
        folder=HERE if who=="execution" else HERE/who
        args=[sys.executable,"-X","utf8","-B","-I","-S",str(folder/"test.py")]
        if who=="critic":args.append("--guard")
        reply=subprocess.check_output(args,cwd=folder,timeout=45,text=True,encoding="utf-8").strip()
        if who in ("execution","critic"):reply=json.loads(reply)
        if who=="critic":assert reply["guard"] and not reply["failed"]
        files={path.name:sha256(path.read_bytes()).hexdigest() for path in sorted(folder.glob("*.py"))}
        rows.append(dict(owner=who,passed=True,output=reply,files_sha256=files))
        print(who,"passed")
    return dict(study="PIP-349",contributors=len(rows),owners=rows,source_time_pins=pins,
                observations=0,verified_trades=0,eligible_votes=0,live_authority=False)


if __name__=="__main__":
    result=(json.dumps(check(),indent=2,sort_keys=True)+"\n").encode()
    path=HERE/"Team.json"
    if sys.argv[1:]==["--record"]:
        with path.open("xb") as f:f.write(result)
    elif sys.argv[1:]!=["--probe"]:
        assert not sys.argv[1:] and path.read_bytes()==result
    print(sha256(result).hexdigest())
