"""PIP-436. Check the scope of PIP-438 against published summaries only."""
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
SEAL = "steps/Proof-608c327195e4.json"
SOURCES = {
    SEAL: "43546e68d51045e721b5f0dfba9433e895b9f35dcdf633d026da27b6b12366bc",
    "steps/Next.json": "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b",
    "steps/size/Agreement.json": "a20043670282d5b865e52ab9a2fc87ab1ae8cece22a09c1252c3b043c8d92b9d",
    "steps/size/README.md": "cbc93400baac434c58aef2849e847c7b705db609357e5bea2b12adb148dfe81d",
    "costs/round29/Review.md": "5089dc61ea7253d5f066222bb913a6f59974ed0eec6c1db6d2eb7b4ccd543f04",
    "costs/round43/Review.md": "fe7f46255124f338d314e2d29525af5fc13711fe2bd3b559a23fefc628c67483",
    "costs/round57/Review.md": "5e852c4e3c0f3651cd97ab6f3423190a9b822f2017c60f6b30b5ae447bcd1d82",
    "evidence/round47/Review.md": "c7a17516e66be92205154069b1e90965fd2e8c4b2ec627900ccb860cfdbf7381",
    "ops/Seventeenth.json": "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a",
}


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    docs = {}
    for path, digest in SOURCES.items():
        raw = (ROOT / path).read_bytes()
        require(sha256(raw).hexdigest() == digest, "Changed summary " + path)
        docs[path] = json.loads(raw) if path.endswith(".json") else raw.decode("utf-8")
    sealed = docs[SEAL]["source"]
    for path, digest in SOURCES.items():
        if path != SEAL:
            require(sealed.get("work/pip-lab-v1/progress50/" + path) == digest,
                    "Unsealed summary " + path)

    market, rule, trace = docs["steps/Next.json"]["steps"][:3]
    require((market["gone"], market["n"]) == (1, 4) and
            market["todo"][3][:2] == ["wait", "Add up the costs"], "Fourth check")
    require((rule["gone"], rule["n"], trace["gone"], trace["n"]) == (0, 1, 0, 1),
            "Rule and paper trace")
    require("50¢ buy price" in market["todo"][2][2] and
            "purchase and setup must fit within 62¢" in market["todo"][3][2],
            "Watch ticket and debit limit")
    watch = docs["costs/round29/Review.md"]
    require("At simulated USDC parity, subtract additional fees on both legs from the "
            "exact-lot minimum sale. At least 47.5¢ must remain." in watch and
            "To recover 95%" in watch, "Watch recovery basis")
    require("purchase, additional entry fees and locked rent must fit within 62¢" in watch
            and "Count an embedded cost once" in watch and "Never credit an expected refund" in watch,
            "Entry cost scope")
    link = docs["evidence/round47/Review.md"]
    require("a separately confirmed cost record" in link and
            "The later pair and costs must stay attached to it" in link,
            "Independent linkage to the first qualifying market")
    costs = docs["costs/round43/Review.md"]
    require("3¢ per side was a reference estimate" in costs and
            "There was no funded quote, fee measurement or sale" in costs, "Reference fee")
    require("rounds 50,000 lamports **up**" in costs and
            "exact message fee and a 50,000-lamport sale allowance" in costs and
            "A separate sale needs its own fee" in costs, "Projection versus receipt")
    cases = docs["costs/round57/Review.md"]
    require("All 24 examples fit the 62¢ cash ceiling. The eight new-bridge cases still fail" in cases
            and "500,000 micro-USDC" in cases, "Cap alone is insufficient")
    sizes = docs["steps/size/README.md"]
    require("The settlement and gas balances are hypothetical" in sizes and
            "The initial 80¢ limit includes costs" in sizes and
            "Amount to request from a price service | 0.706546 USDC" in sizes,
            "Conditional size differs from the watch ticket")
    agreement = docs["steps/size/Agreement.json"]
    require((agreement["possible"], agreement["cases"]) == (16, 24) and
            agreement["price_pairs"] == agreement["verified_trades"] == 0 and
            agreement["trade_approval"] is False, "Sizing scenarios carry zero proof credit")
    rows = trace["todo"]
    require("Save a new signal before the buy" in rows[0] and
            "setup and fees from the $8 balance" in rows[1][2] and
            "refunded separately" in rows[1][2], "Signal and separate reserve")
    require("Price the same units at the required exit" in rows[2] and
            "exit time or the first stop" in rows[2][2] and "Keep the debit open" in rows[2][2],
            "No substitute exit")
    require("A fully recorded loss still counts" in rows[3][2] and
            "purchase, sale and remaining cash independently" in trace["next"],
            "Trace acceptance")
    status = docs["ops/Seventeenth.json"]
    require(status["step_credit"] == status["verified_trades"] == 0 and
            status["live_authority"] is False, "Current evidence hold")
    return {
        "decision": "PIP-438 can identify conditional cost limits only. Market stays 1/4 and the $8 paper trace stays 0/1.",
        "disproof": "All 24 watch-size examples fit 62¢, yet eight failed opening. The separate sizing study found room in 16 of 24 cases and supplied zero price pairs.",
        "next_test": "Apply PIP-437 receipt checks to a future first qualifying market and match its exact pair to separately verified costs. Keep unknown charges or deposits unresolved. For the later trace require fresh prices at the exact affordable size under the frozen rule.",
        "checks": checks,
        "claims": {
            "fourth_check": "For 0.500000 USDC at par, entry including setup, additional fees and locked rent must fit 62¢. The exact-lot minimum sale less both additional fees must retain at least 47.5¢ (95%). This permits a loss. Count embedded costs once and assume no refund.",
            "size": "A hypothetical $8 balance with an 80¢ tier, new bridge and 170-byte destination required a 0.706546 USDC quote in the saved example. The watch price cannot transfer.",
            "fees": "The 3¢ watch estimate and rounded 50,000-lamport projection are distinct. A prepared purchase uses the measured message fee and reserves a sale allowance. The sale needs its own evidence.",
            "trace": "Save the signal before purchase. Reconcile the $8 debit, separate rent, same units at the required exit or first stop, net proceeds and remaining cash independently. A missing sale leaves the debit open. A documented loss can count.",
        },
    }
