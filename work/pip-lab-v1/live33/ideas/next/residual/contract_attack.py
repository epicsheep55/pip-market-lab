"""Keep a separate original root, then test the export and receipt set independently."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
HARNESS = "70198bb89e9fa43341a284ce6ac43d7d631c1edff38818d2f61a3614d758a8fb"
FIRST = "3becbb42449ee7d0351505b1fec03dd6d3e4da79fcd8eab1fcd4cfdf9173c390"


def edit(pin):
    assert type(pin) is str and len(pin)==64
    return ("0" if pin[0]!="0" else "1")+pin[1:]


def malformed(pins):
    last = "review/8730"
    for key in ("review/0","review/4368",last):
        x = dict(pins)
        del x[key]
        yield "missing_"+key,x
        x = dict(pins)
        x[key] = edit(x[key])
        yield "changed_"+key,x
    for key in ("review/00","review/-6","review/8736","extra"):
        x = dict(pins)
        x[key] = pins["review/0"]
        yield "extra_"+key,x
    x = dict(pins)
    x["review/00"] = x.pop("review/0")
    yield "same_count_alias",x
    x = dict(pins)
    x["review/0"],x[last] = x[last],x["review/0"]
    yield "swapped_review_values",x


def audit(challenge, verify_export, seal):
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert sha256((HERE/"terminal.py").read_bytes()).hexdigest()==HARNESS
    assert sha256((HERE/"Terminal.json").read_bytes()).hexdigest()==FIRST
    tester = run_path(str(HERE/"terminal.py"))
    untouched = {}
    root = None
    saved = None

    def capture(frames, *, synthetic, observe):
        nonlocal root, saved
        receipts = {}
        def separate(name,pin):
            assert name not in receipts
            receipts[name] = deepcopy(pin)
            observe(name,pin)
        report = challenge(frames,synthetic=synthetic,observe=separate)
        if report["withheld"] is False:
            assert root is None and len(receipts)==1458
            untouched.update(receipts)
            # The observer commits once, before any exported value is passed to a mutation.
            root = seal(deepcopy(untouched))
            saved = deepcopy(report)
        return report

    def trusted_verify(report,receipts):
        assert root is not None
        return verify_export(report,receipts,root)

    base = tester["audit"](capture,trusted_verify)
    assert not base["raw_accepted"], base["raw_accepted"]
    assert root==seal(untouched) and saved is not None
    assert verify_export(deepcopy(saved),dict(untouched),root) is not False
    def reject(label,receipts,expected):
        try:
            outcome = verify_export(deepcopy(saved),dict(receipts),expected)
        except (ValueError,AssertionError,KeyError) as exc:
            return str(exc) or type(exc).__name__
        assert outcome is False, f"Receipt edit accepted: {label}"
        return "explicit false"

    wrong_root = reject("root",untouched,edit(root))
    original, recalculated = {}, {}
    for name,bad in malformed(untouched):
        fake = seal(bad)
        assert fake!=root
        original[name] = reject(name,bad,root)
        recalculated[name] = reject(name,bad,fake)
    assert len(original)==len(recalculated)==12
    assert seal(untouched)==root and verify_export(deepcopy(saved),dict(untouched),root) is not False
    return dict(terminal_harness=HARNESS,prior_proof=FIRST,original_root=root,
                wrong_root=wrong_root,original_root_rejections=original,
                recalculated_root_rejections=recalculated,regression=base,
                retained_original=True,synthetic=True,real_authority=False)
