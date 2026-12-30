"""Deterministic metadata for a private offline SEC projection."""
from sectors import HERE, ROW_PIN, pin
import json


def metadata(totals, turnover):
    def read_json(name):
        return json.loads((HERE/name).read_bytes())
    sec = read_json("Archive.json")
    sid = read_json("SicTable.json")
    index = read_json("Index.json")
    projection = read_json("Projection.json")
    hashes = {f:pin(HERE/f) for f in ("rows.jsonl","filings.jsonl","sales.jsonl","sub.csv",
               "facts.csv","lines.csv","codes.json","Archive.json","Projection.json","SalesProjection.json",
               "Index.json","Package.json","Members.json","SicTable.json","Freeze.json")}
    return dict(source="sec_fsds_2026q3",sources=[index["url"],sec["url"],sid["url"],
                "https://www.sec.gov/files/financial-statement-data-sets.pdf",
                "https://www.sec.gov/about/developer-resources"],
                retrieved_utc=sec["retrieved_utc"],asof="2026-09-30",status="partial",rows=totals["rows"],
                counts=totals,sales=turnover,archive=sec,sub=projection["counts"],
                inputs=dict(directory="../dataset/first/rows.jsonl",directory_sha256=ROW_PIN,
                            source_asof=None,quarter="2026 Q3",filing_dates="2026-07-01 through 2026-09-30"),
                scope="Industry as filed in SEC Q3 2026. Primary directory kinds common, adr and reit. Unknown listings have a separate issuer-only table.",
                files={"rows.jsonl":"All primary listings including holds, keyed on source, venue, symbol and issuer_id.",
                       "filings.jsonl":"Only sectors matched on exact issuer_id for kind unknown, one row per issuer. No security type inferred.",
                       "sales.jsonl":"Unique comparable positive annual revenue by issuer_id for kind common only. Missing is unknown."},
                units="SIC is a four-character string. Revenue is unscaled nominal USD for four quarters ending 2026-06-30.",
                terms="Public SEC bulk financial statement data for private research. One ZIP request and two reference documents in the collector, no securities requests or raw ZIP retention. Public filing fields only.",
                limitations=["Quarterly submission evidence can be incomplete, amended or stale. Effective directory date unknown.",
                             "Only the primary CIK in SUB is joined. Differing or missing issuer codes are withheld.",
                             "Broad SIC groupings are descriptive. Blank checks have their own label. Industry does not establish security type.",
                             "Issuer counts overlap across instrument kinds. The known stock population here is XNAS only.",
                             "The $100m threshold is an illustrative sales screen. Fiscal dates, tag definitions, statement scope and positive-value constraints leave most issuers unmeasured. No current market value or trade evidence."],
                hashes=hashes)

