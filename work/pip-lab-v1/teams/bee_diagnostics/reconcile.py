"""Post-score report. Compare independently produced results without importing either scorer."""
from datetime import datetime, UTC
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MAIN = "72aebc32ab9b431a04a11b89b6a10eb18c28ee735cc8acb668cb1ca24346c4d5"
PEER = "57a481114466d99b9fef882f8a31a3de38f5ba2d453f9f975e83e4ca2e84aff5"


def bound(name, expected):
    data = (HERE / name).read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError("changed " + name)
    return data


def compare(left, right):
    if type(left) is not type(right) or left != right:
        raise ValueError("mismatch")


def tested(left, right):
    compare(left, right)
    if right is None:
        change = 0
    elif type(right) is bool:
        change = int(right)  # False and zero would otherwise compare equal.
    else:
        change = right + 1
    try:
        compare(left, change)
    except ValueError:
        return 1
    raise ValueError("alteration went undetected")


def record(name, data):
    target = HERE / name
    if not target.exists():
        with target.open("xb") as handle:
            handle.write(data)
    digest = sha256(data).hexdigest()
    bound(name, digest)
    return digest


def usd(value):
    if value is None:
        return "unknown"
    sign = "−" if value < 0 else "+" if value else ""
    return f"{sign}${abs(value) // 1000000}.{abs(value) % 1000000:06d}"


def run():
    if sys.version_info[:2] != (3, 12) or not (
            sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError("use Python 3.12 -B -I -S")
    receipt = json.loads(bound("Receipt.json", MAIN))
    freeze = json.loads(bound("Freeze.json", receipt["freeze"]))
    for name, h in freeze["files"].items():
        bound(name, h)
    protocol = json.loads(bound("../../protocol.json", freeze["protocol"]))["data"]
    main = {k: json.loads(bound(k, h)) for k, h in receipt["outputs"].items()}
    hashes = {}
    for line in bound("review/Final.sha256", PEER).decode("ascii").splitlines():
        h, filename = line.split("  ")
        bound("review/" + filename, h)
        hashes[filename] = h
    def review(name):
        return json.loads(bound("review/" + name, hashes[name]))
    totals = main["Totals.json"]
    decisions = main["Readings.json"]
    times = main["Times.json"]
    peer = review("Accounts.json")
    other = review("Readings.json")
    proof = review("Proof.json")
    keys = {f"{group}/{i:02}" for group in ("majors", "solana") for i in range(1, 13)}
    for table in (totals, decisions, times, peer, other):
        compare(set(table), keys)
    compare(proof["by_account"], hashes["Accounts.json"])
    compare(proof["readings"], hashes["Readings.json"])
    compare(hashes["Readings.json"], receipt["outputs"]["Readings.json"])
    fields = cells = common = rows = present = 0
    mapping = {"max_negative_run": "longest_loss", "no_full_reading": "accounts_without_readings"}
    periods = {"resolved":"resolved", "unresolved_prefixes":"unresolved_prefix",
               "all_recorded":"including_prefixes"}
    for src, dst in periods.items():
        for k, val in proof[src].items():
            common += tested(main["Summary.json"]["all"][dst][mapping.get(k, k)], val)
    example = []
    amounts = []
    doc = ["# The 24 original accounts", "",
           "All amounts are USD changes over each independent $8 simulation. A missing final sale leaves the account total unknown. The counts then cover only the priced portion.",
           "",
           "The three counts in each outcome column are gains, unchanged amounts and losses. Erased counts price gains that failed to pay the charges. The run is the longest consecutive sequence of strictly negative net sales.",
           "",
           "A reading uses 52 earlier settled sales from that account. A majority requires at least 27 gains. The last count shows histories whose summed net change exceeded zero. A dash means no complete history was available."]
    for account in sorted(keys):
        row = totals[account]
        compare(set(peer[account]), set(peer["majors/01"]))
        for k, reference in peer[account].items():
            fields += tested(row[k], reference)
        compare(len(decisions[account]), row["closed"] + int(row["unresolved"]))
        positive = 0
        for i, (d, left, right) in enumerate(zip(times[account], decisions[account],
                                                other[account], strict=True), 1):
            rows += 1
            if left is None or right is None:
                cells += tested(left, right)
                continue
            compare(len(left), 3)
            present += 1
            for x, y in zip(left, right, strict=True):
                cells += tested(x, y)
            gross, net, change = left
            amounts.append(net)
            positive += int(change > 0)
            if gross > 26 and not row["unresolved"]:
                example.append((d, account, i, gross, net, change))
        group, rid = account.split("/")
        if rid == "01":
            from_month, until_month = protocol["periods"][group][-2:]
            doc += ["", "## " + ("Broad basket" if group == "majors" else "Solana basket"),
                    "", f"From {from_month} up to {until_month}, excluding the final month.", "",
                    "| Rule | Sales | Price + / 0 / − | Net + / 0 / − | Erased | Loss run | Price total | Net total | Readings | Majorities price / net | Positive sums |",
                    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        def signs(tag):
            return " / ".join(str(row[tag + "_" + key]) for key in ("positive","zero","negative"))
        rule = protocol["arms"][int(rid)-1]
        majority = f"{row['gross_majority']} / {row['net_majority']}" if row["full_readings"] else "—"
        doc.append("| " + " | ".join(map(str, (rid + " " + rule, row["closed"], signs("gross"),
                   signs("net"), row["flipped"], row["longest_loss"], usd(row["gross_sum"]),
                   usd(row["net_sum"]), row["full_readings"], majority,
                   positive if row["full_readings"] else "—"))) + " |")
    compare(rows, proof["decision_checks"])
    compare(rows, receipt["decisions"])
    compare(present, proof["all_recorded"]["full_readings"])
    when, account, decision, before, after, total = min(example)
    case = dict(utc=datetime.fromtimestamp(when, UTC).isoformat(), account=account,
                purchase_number=decision, gross_positive=before, net_positive=after, net_micros=total)
    doc += ["", "[Methods and limitations](README.md) · [All account fields](Totals.json) · "
            "[Ordered readings](Readings.json) · [Decision times](Times.json)"]
    md = record("Accounts.md", ("\n".join(doc) + "\n").encode("utf-8"))
    result = dict(main_receipt=MAIN, review_manifest=PEER, common_account_fields=fields,
                  common_summary_fields=common, decision_rows=rows, full_readings=present,
                  unavailable=rows-present, reading_cells_including_nulls=cells,
                  altered_values_rejected=common+fields+cells, byte_equal_readings=hashes["Readings.json"],
                  max_net_wins_in_prior_52=max(amounts), first_resolved_price_majority=case,
                  accounts_markdown=md)
    payload = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")
    print(record("Verification.json", payload))


if __name__ == "__main__":
    run()
