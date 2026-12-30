"""One documented site-use page. No rates or requests in verification."""
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent
URL = "https://home.treasury.gov/subfooter/site-policies-and-notices"


def parse(raw):
    html = runpy.run_path(str(ROOT / "docs_once.py"))["Inspect"]()
    html.feed(raw.decode("utf-8-sig"))
    bits = " ".join(" ".join(html.bits).split()).split(". ")
    return dict(facts=[b[:550] for b in bits if any(t in b.lower() for t in
                ("permission","automated","use ", "reproduc","public domain","copyright",
                 "distribut","prohibit","restrict","license","access","approval"))][:22])


if __name__ == "__main__":
    assert ["Site Policies and Notices",URL] in json.loads((ROOT/"docs/Facts.json").read_bytes())["links"]
    public = runpy.run_path(str(ROOT/"public.py"))
    public["PATHS"]["policy"]=("/subfooter/site-policies-and-notices",750000)
    print(public["once"]("policy",parse))
