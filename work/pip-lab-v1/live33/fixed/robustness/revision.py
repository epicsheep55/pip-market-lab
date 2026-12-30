"""Construct the revised offline proposal from the previous draft, preserving that draft."""
from difflib import unified_diff
from pathlib import Path
import hashlib
from clock_model import source_text
import proposal as initial

HERE = Path(__file__).resolve().parent
DRAFT = HERE/"proposal"/"data"/"entry_quotes.py"
FINAL = HERE/"v2"/"data"/"entry_quotes.py"

def source():
    assert hashlib.sha256(DRAFT.read_bytes()).hexdigest()=="e55a619d1c872f15806af027ac25d954448391ba9b71fcf61202cf336ffee48c"
    text=initial.staged()
    assert text==DRAFT.read_text(encoding="utf-8")
    def change(before,after):
        nonlocal text
        assert text.count(before)==1, before
        text=text.replace(before,after)

    change("    next_alternate: float = 0", """    next_alternate: float = 0
    reference_until: float = 0  # Set on each reference entry while the pair lock is held.""")
    change("""    pace.due = time.monotonic() + _GAP
    at = time.time()
    if preview_point:""", """    if reference_guard is None:
        pace.due = time.monotonic() + _GAP
    elif not preview_point:
        raise Unavailable("invalid reference preview")
    at = time.time()
    if preview_point:""")
    change("""        if reference_guard is not None:
            _reference_check(reference_guard, c, usdc, deadline)
        data = await _request""", """        if reference_guard is not None:
            _reference_check(reference_guard, c, usdc, deadline)
            at = time.time()
            if not route_preview.eligible(c, at):
                raise Unavailable("expired market evidence")
            # Base spacing on dispatch after the synchronous proof callback.
            sent = time.monotonic()
            if sent >= deadline:
                raise TimeoutError
            if entry is None:
                pace.reference_until = sent + 12
            elif sent > pace.reference_until or not entry[0] <= at <= entry[0] + 12:
                raise Unavailable("expired round trip")
            pace.due = sent + _GAP
        data = await _request""")
    change("""            now = time.time()
            if not at <= back_at <= now <= at + 12:""", """            if reference_guard is not None:
                _reference_check(reference_guard, c, usdc, deadline)
            now = time.time()
            if not at <= back_at <= now <= at + 12:""")
    change("""            if reference_guard is not None:
                _reference_check(reference_guard, c, usdc, deadline)
        return replace(empty, quote_at=at""","""            if reference_guard is not None:
                finished = time.monotonic()
                if finished >= deadline:
                    raise TimeoutError
                if finished > pace.reference_until:
                    raise Unavailable("expired round trip")
        return replace(empty, quote_at=at""")
    return text

def diff():
    return "".join(unified_diff(source_text().splitlines(True),source().splitlines(True),
                                fromfile="a/data/entry_quotes.py",tofile="b/data/entry_quotes.py"))

if __name__=="__main__":
    data=source()
    compile(data,"<unapplied revision>","exec")
    FINAL.parent.mkdir(parents=True,exist_ok=True)
    FINAL.write_text(data,encoding="utf-8",newline="\n")
    (FINAL.parents[1]/"entry_quotes.patch").write_text(diff(),encoding="utf-8",newline="\n")
    print(hashlib.sha256(FINAL.read_bytes()).hexdigest())
