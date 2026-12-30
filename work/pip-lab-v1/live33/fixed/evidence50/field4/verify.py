"""Read-only independent endpoint. Opens only sealed registration, ledger, detail, cuts and three rounds."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
READER=HERE.parent/"sixty"
DATA=HERE.parents[1]/"operator/sixty/one"
SEAL="1e91328be2a451e9c0d853863207e61e27ea60436d5e959aea06a8b369856a72"
CODE="c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f"


def digest(data):
    return sha256(data).hexdigest()


def need(ok):
    if not ok:
        raise ValueError("study or reader does not match the frozen contract")


def check():
    seal=(READER/"Reader.json").read_bytes()
    need(digest(seal)==SEAL)
    need(all(digest((READER/f).read_bytes())==v for f,v in json.loads(seal)["files"].items()))
    module=run_path(str(READER/"second.py"))
    decode,encode=module["decode"],module["canonical"]
    def raw(name):
        path=DATA/(name+".json")
        need(not path.is_symlink() and path.resolve().parent==DATA.resolve())
        return path.read_bytes()
    obs=raw("Observations")
    research,detail=raw("Research"),raw("Detail")
    reg=decode(research)
    need(reg.get("synthetic",False) is False and reg["code"]==CODE)
    need(reg["trial"]=="0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6")
    need(digest(encode(reg["pins"]))=="986355b387caf5929bb8d250b5350baf90384b9e20feae0be6984906708efe1c")
    rounds=[raw("Round%d"%n) for n in range(1,4)]
    cuts=decode(detail)["cuts"]
    need([x["position"] for x in cuts]==list(range(1,len(cuts)+1)))
    packet=[raw("Cut%02d"%n) for n in range(1,len(cuts)+1)]
    answer=module["calculate"](research,obs,detail,rounds,packet)
    need(answer["synthetic"] is False and answer["credit"]==0 and answer["live_authority"] is False)
    return encode(answer)


if __name__=="__main__":
    receipt=check()
    need(receipt==(HERE/"Reviewed.json").read_bytes())
    need(digest(receipt)=="e6d1a6cc7f90d51ccf28f589410a07c675f50e1b81bd76d1ea3772a9fc192646")
    detail=json.loads((DATA/"Detail.json").read_bytes())
    legs=[r for r in detail["requests"] if r["kind"]!="price"]
    rows={(x["position"],x["slot"]):x for x in detail["details"]}
    need([(r["position"],r["slot"],r["kind"],r["amount"]) for r in legs]==[
        (1,1,"entry",600000),(1,1,"sale",614086023),(4,2,"entry",600000),(8,3,"entry",600000)])
    for r in legs:
        record=rows[r["position"],r["slot"]]
        need(r["method"]=="order" and r["bps"]==record[r["kind"]+"_bps"]==74)
        need(r["kind"]=="entry" or r["amount"]==record["entry_minimum"])
        need(record["fresh_all"] is False)
    print("PASS frozen reader",digest(receipt))
