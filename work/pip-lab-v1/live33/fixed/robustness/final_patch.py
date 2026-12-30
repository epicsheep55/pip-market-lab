"""Offline revision. Preserve v2 and cover one early timer wake without dispatching early."""
from pathlib import Path
from difflib import unified_diff
from hashlib import sha256
import revision
from clock_model import source_text

HERE=Path(__file__).resolve().parent
TARGET=HERE/"v3"/"data"/"entry_quotes.py"
PATCH=HERE/"v3"/"entry_quotes.patch"

def source():
    original=revision.FINAL.read_bytes()
    assert sha256(original).hexdigest()=="1f863ef3106bda25c98807640c0ca9fa7df7d2398fcd2ae92cbd682fda643e32"
    data=original.decode("utf-8")
    assert data==revision.source()
    before="        await asyncio.sleep(wait)\n    endpoint ="
    after='''        await asyncio.sleep(wait)
        # A timer may wake early. Wait once for any remaining gap and verify
        # the actual boundary at dispatch instead of relying on sleep alone.
        if reference_guard is not None:
            remaining = pace.due - time.monotonic()
            if remaining > 0:
                await asyncio.sleep(remaining)
    endpoint ='''
    assert data.count(before)==1
    data=data.replace(before,after)
    before="""            if sent >= deadline:
                raise TimeoutError"""
    after=before+'''
            if sent < pace.due:
                raise Unavailable("reference pacing incomplete")'''
    assert data.count(before)==1
    return data.replace(before,after)

def patch():
    return "".join(unified_diff(source_text().splitlines(True),source().splitlines(True),
                                fromfile="a/data/entry_quotes.py",tofile="b/data/entry_quotes.py"))

if __name__=="__main__":
    variant=source()
    compile(variant,"<unapplied proposed timing guard>","exec")
    TARGET.parent.mkdir(parents=True,exist_ok=True)
    TARGET.write_text(variant,encoding="utf-8",newline="\n")
    PATCH.write_text(patch(),encoding="utf-8",newline="\n")
    print(sha256(TARGET.read_bytes()).hexdigest())
