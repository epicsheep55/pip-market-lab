"""Export synthetic inputs for the operator's independent ledger process."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import preflight
import reader
import test_reader


def scenarios():
    return {
        **preflight.samples(),
        "switching": {"amounts": {(0, "RAY.0.minimum"): 612_000, (0, "PYTH.0.minimum"): 612_000,
                                  (1, "RAY.0.minimum"): 630_000, (2, "RAY.0.minimum"): 610_000}},
        "funding": {"amounts": {(i, "JUP.1.minimum"): 1 for i in range(2, 22)}},
        "absence": {"errors": {(1, "RAY.0.buy"): "asset", (2, "WSOL.1.minimum"): "fee",
                               (4, "JUP.3.expected"): "no_offer", (21, "WSOL.20.minimum"): "http"}},
        "one_pair": {"missing": set(range(3,22))},
        "no_pairs": {"missing": set(range(22))},
    }


def exported():
    examples = {}
    for name, scenario in scenarios().items():
        with TemporaryDirectory(dir=HERE) as root:
            study, seal, receipts = test_reader.fixture(Path(root), **scenario)
            records = reader.load_pinned(study, seal, receipts, test_reader.FINISH)[1]
            examples[name] = records
    return reader.encode(examples)


if __name__ == "__main__":
    reader.require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
                   and __debug__ and sys.version_info[:2] == (3, 12), "use Python 3.12 -B -I -S")
    reader.require(sys.argv[1:] in ([], ["write"]), "verify with no arguments")
    file = HERE / "Synthetic-inputs.json"
    body = exported()
    if sys.argv[1:] == ["write"]:
        with file.open("xb") as f:
            f.write(body)
    reader.require(file.read_bytes()==body, "fixture mismatch")
    print(len(json.loads(body)), "synthetic cases", reader.sha(body))
