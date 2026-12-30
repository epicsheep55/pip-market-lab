"""Build just the reviewed supplemental diagnostics. All files remain research copies."""
from pathlib import Path
import sys,hashlib,json,difflib
HERE=Path(__file__).resolve().parent
FIX=HERE.parent
BASE=HERE/'trial01'
OUT=HERE/'layer02'
def load(p):
    assert p.is_file() and p.resolve()==p and p.is_relative_to(FIX)
    return p.read_text(encoding='utf8')
def subst(s,b,a):
    assert s.count(b)==1,b[:90]
    return s.replace(b,a)
def store(name,content):
    compile(content,name,'exec')
    dest=OUT/name
    assert dest.resolve()==dest and dest.is_relative_to(OUT)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open('x',encoding='utf8',newline='\n')as f:f.write(content)
def owned():
    manifest=json.loads((HERE/'trial01.json').read_bytes())
    assert all(hashlib.sha256((BASE/k).read_bytes()).hexdigest()==v for k,v in manifest.items())

def split_reader():
    base=load(BASE/'data/entry_quotes.py')
    delta=load(FIX/'dataset/attribution/entry_quotes.patch').rstrip('\n')+'\n'
    assert delta.startswith('--- a/data/entry_quotes.py\n+++ b/data/entry_quotes.py\n')
    blocks=delta.split('@@\n')[1:]
    assert len(blocks)==3
    for block in blocks:
        lines=block.split('\n@@')[0].splitlines(True)
        assert all(l[0] in (' ','+') for l in lines)
        before=''.join(l[1:]for l in lines if l.startswith(' '))
        after=''.join(l[1:]for l in lines)
        base=subst(base,before,after)
    return base

def pipeline():
    p=load(FIX/'validation/publication/core/pipeline.py')
    p=subst(p,'from data.entry_quotes import check_preview_rate, clear_quote, enrich_quotes',
            'from data.entry_quotes import capture_split, check_preview_rate, clear_quote, enrich_quotes')
    p=subst(p,'''        routed = await asyncio.gather(*(self._routes(client, tokens[i], book, defer=i in deferred,
                                                     **route_args(i)) for i in order))''','''        # Keep the first refusal associated with this task, even when quote
        # priorities reorder candidates. Never put this detail on a ballot.
        split_details = {}

        async def route(i):
            token = tokens[i]
            if not (self.watching and self.mode == "live" and book.get("reference_only") is True):
                return await self._routes(client, token, book, defer=i in deferred, **route_args(i))
            with capture_split() as codes:
                result = await self._routes(client, token, book, defer=i in deferred, **route_args(i))
            if (len(codes) == 1 and result.source == "live" and result.quote_full is False
                    and (result.mint, result.pair) == (token.mint, token.pair)):
                split_details[i] = (result.mint, result.pair, result.quote_status, codes[0])
            return result

        routed = await asyncio.gather(*(route(i) for i in order))''')
    p=subst(p,'''            self.status["quote_monitor"] = summarize_quotes(self.status)''','''            for i, (mint, pool, reason, code) in split_details.items():
                row = self.status["scans"][i]
                if (row.get("quote_coverage") is False and row.get("quote_status") == reason
                        and row.get("reference_only") is True and row["approved"] is False
                        and (tokens[i].mint, tokens[i].pair, tokens[i].quote_status) == (mint, pool, reason)):
                    # Bind anonymous diagnostics to the exact row. No provider data.
                    row["reference_split"] = [row["cycle"], row["evidence_hash"], code]
            self.status["quote_monitor"] = summarize_quotes(self.status)''')
    return p

def display():
    s=load(BASE/'dashboard/server.py')
    s=subst(s,'import os\n','import os\nimport re\n')
    s=subst(s,'def _status(row: dict) -> dict:', '''def _split_cause(raw, shown, cycle):
    """Publish only a verified reference refusal on this same review."""
    item = raw.get("reference_split")
    if (type(item) is not list or len(item) != 3 or type(item[0]) is not int or item[0] != cycle
            or raw.get("cycle") != cycle or raw.get("reference_only") is not True
            or raw.get("entered") is not False or raw.get("approved") is not False
            or type(item[1]) is not str or item[1] != raw.get("evidence_hash")
            or not re.fullmatch("[a-f0-9]{64}", item[1]) or type(item[2]) is not str
            or shown.get("quote_coverage") is not False
            or raw.get("quote_status") != shown.get("quote_status")):
        return None
    match = re.fullmatch(r"(entry|exit)_(bridge|candidate)_(bad_bps|alternatives3|alternatives_other|both3|both_other)", item[2])
    if not match or shown.get("quote_status") != match[1] + " unsupported route split":
        return None
    cause = match[3]
    if cause == "bad_bps":
        return "allocation"
    return "both" if cause.startswith("both") else "alternatives"


def _status(row: dict) -> dict:''')
    return subst(s,'''                view["quote_monitor"] = monitor''','''                view["quote_monitor"] = monitor
                for original, displayed in zip(row["scans"], view["scans"]):
                    if cause := _split_cause(original, displayed, row["cycle"]):
                        displayed.update(reference_only=True, quote_split_cause=cause)''')

if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__
    owned()
    items=[('data/entry_quotes.py',split_reader()),('core/pipeline.py',pipeline()),('dashboard/server.py',display())]
    for name,src in items:store(name,src)
    print([(k,len(v))for k,v in items])
