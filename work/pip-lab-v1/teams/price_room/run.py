"""Run with the existing Python 3.12 and -B -I -S. No network, app or wallet imports."""
from datetime import datetime, UTC
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import evidence as src
import frontier
import cases


def verify(create=False):
    protocol=src.verify_inputs()
    names=("run.py","evidence.py","frontier.py","cases.py","Freeze.json")
    files={f:src.digest(HERE/f) for f in names}
    checks=cases.checks()
    path=HERE/"Code.json"
    if create and not path.exists():
        src.emit("Code.json",src.json_data(dict(utc=datetime.now(UTC).isoformat(),
            chronology="Accounting design and evidence.py/frontier.py preceded the independent preliminary message. This driver and code receipt followed it and precede the lead price replay.",
            sha256=files,synthetic=checks)))
    frozen=src.read(path)
    src.require(files==frozen["sha256"] and checks==frozen["synthetic"],"code seal or tests")
    return protocol


def main():
    src.require(sys.argv[1:] in (["check"],["seal"],["run"]),"check, seal or run")
    if sys.argv[1]=="check":
        src.verify_inputs()
        print(cases.checks())
        return
    spec=verify(sys.argv[1]=="seal")
    print("Code seal",src.digest(HERE/"Code.json"))
    if sys.argv[1]=="seal":
        return
    coverage,books=src.archived(spec)
    results=frontier.score(coverage,books)
    verify()
    files={"Code.json":src.digest(HERE/"Code.json")}
    for name,doc in results.items():
        raw=src.csv_data(doc) if name.endswith(".csv") else src.json_data(doc)
        files[name]=src.emit(name,raw)
    src.emit("Receipt.json",src.json_data(dict(task="PIP-190",sha256=files,freeze=src.FREEZE,
        scope="PIP-187 original standard choices, no new selections",counts=results["Summary.json"]["counts"])))
    print(src.json_data(results["Summary.json"]["counts"]).decode("ascii"))
    for d in results["Joint.json"]:
        if d["bp"] in src.RATES:
            print(d)


if __name__=="__main__":
    main()
