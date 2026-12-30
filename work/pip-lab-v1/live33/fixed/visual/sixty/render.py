"""Preview-only renderer. No public source adapter and no balance or trading access."""
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve().parent
CLOSURES={"complete":"Completed example","preflight":"Stopped before the first screen","interrupted":"Interrupted example"}
SCREENS={"full":"Full","partial":"Partial","empty":"Empty","interrupted":"Interrupted","missing":"Missing"}
STAGES={
    "repeat":"Repeat","screen":"Screening","size":"Sizing","timing":"Timing",
    "entry":"Entry","reverse":"Resale","review":"Review","verified":"Verified","missing":"Missing"
}
REASONS={
    "repeat":{"repeat":"Already seen"},
    "screen":{"safety":"Safety hold","migration":"Pool proof missing","macro":"Market trend hold","unknown":"Cause unknown"},
    "size":{"below_floor":"Below minimum","unsupported":"Unsupported size","no_plan":"No eligible plan"},
    "timing":{"deadline":"Deadline reached","expired":"Expired evidence","timeout":"Timed out"},
    "entry":{"refused":"Price refused","transport":"Request failed","impact":"Impact limit"},
    "reverse":{"refused":"Price refused","transport":"Request failed","impact":"Impact limit"},
    "review":{"mismatch":"Details differ","unverified":"Proof missing","late":"Too late"},
    "verified":{"matched":"Both prices"},
    "missing":{"unsent":"No request sent","absent":"No result"}
}


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def obj(x,*keys):
    require(type(x) is dict and set(x)==set(keys),"record shape")


def validate(data):
    obj(data,"source","closure","positions")
    require(type(data["source"]) is str and data["source"]=="synthetic","preview data only")
    close=data["closure"]
    require(type(close) is str and close in CLOSURES,"closure")
    positions=data["positions"]
    require(type(positions) is list and len(positions)==12,"all 12 original positions required")
    ended=False
    for i,row in enumerate(positions,1):
        obj(row,"position","state","slots")
        require(type(row["position"]) is int and row["position"]==i,"original position")
        state,slots=row["state"],row["slots"]
        require(type(state) is str and state in SCREENS,"screen state")
        require(not ended or state=="missing","cannot resume")
        require(type(slots) is list and len(slots)<=3,"up to three picks")
        require(state not in ("empty","missing") or not slots,"picks on empty or missing screen")
        if state in ("interrupted","missing"):
            ended=True
        for j,s in enumerate(slots,1):
            obj(s,"slot","assigned","stage","reason","minimum")
            require(type(s["slot"]) is int and s["slot"]==j,"slot order")
            assigned,k,why,minimum=(s[key] for key in ("assigned","stage","reason","minimum"))
            require(type(assigned) is bool,"assignment")
            require(type(k) is str and k in STAGES and type(why) is str and why in REASONS[k],"reason")
            if k in ("repeat","screen","size"):
                require(not assigned,"unexpected assignment")
            if k in ("entry","reverse","review","verified"):
                require(assigned,"missing assignment")
            if k=="verified":
                require(type(minimum) is int and minimum==591153,"synthetic minimum")
            else:
                require(minimum is None,"no matched pair")
    require((close=="complete")== (not ended),"closure status")
    if close=="preflight":
        require(all(p["state"]=="missing" for p in positions),"preflight must precede collection")
    return data


def cents(micro):
    n=abs(micro)
    v=("%d.%04d"%(n//10000,n%10000)).rstrip("0").rstrip(".")
    return ("−" if micro<0 else "")+v+"¢"


def reasons(slots,assigned):
    failures=Counter(s["stage"] for s in slots if s["assigned"] and s["stage"]!="verified")
    holds=Counter(s["stage"] for s in slots if not s["assigned"] and s["stage"]!="repeat")
    if failures:
        main,metric=failures,"Assigned cases without a verified pair"
    elif holds:
        main,metric=holds,"Holds before assignment"
    elif assigned:
        return "Every assignment in this example had a verified pair."
    elif slots:
        return "No assignment. Only repeat or unavailable records remained."
    else:
        return "No slots were recorded, so no assignment could be assessed."
    headline=" · ".join(f"{STAGES[k]} {v}" for k,v in main.most_common())
    return f'{metric} <b>{headline}</b>'


def cell(p,j):
    n=p["position"]
    if len(p["slots"])<j:
        missing=p["state"] in ("missing","interrupted")
        label="Unknown" if missing else "No pick"
        return f'<td class="blank" id="slot-{n}-{j}">{label}</td>'
    s=p["slots"][j-1]
    k=s["stage"]
    assigned=s["assigned"]
    css="match" if k=="verified" else "attempt" if assigned else "hold" if k!="repeat" else "repeat"
    line=STAGES[k]
    if k in ("timing","missing"):
        line+= " · Assigned" if assigned else " · Held"
    return (f'<td class="{css}" id="slot-{n}-{j}"><b>{line}</b>'
            f'<small>{REASONS[k][s["reason"]]}</small></td>')


def table(rows):
    output=[]
    for p in rows:
        n=p["position"]
        label=SCREENS[p["state"]]
        output.append(f'<tr id="screen-{n}"><th scope="row">{n}<small>{label}</small></th>'
                      + "".join(cell(p,j) for j in (1,2,3))+"</tr>")
    return "\n".join(output)


def matched(rows):
    pairs=[(p["position"],s["slot"],s["minimum"]) for p in rows for s in p["slots"] if s["stage"]=="verified"]
    if not pairs:
        return ""
    lines="".join(f'<li>Screen {n}, slot {slot} · {cents(v)} minimum · <b>{cents(v-40000)} after fees</b></li>'
                  for n,slot,v in pairs)
    return f"""<section class="model" aria-labelledby="model-title"><h2 id="model-title">An illustrative fee check</h2>
    <p>For each verified example, assume $1 per USDC and 2¢ each way. This subtracts 4¢ from the resale minimum before setup.</p>
    <ul>{lines}</ul></section>"""


def render(data):
    validate(data)
    rows=data["positions"]
    slots=[s for p in rows for s in p["slots"]]
    a=sum(s["assigned"] for s in slots)
    v=sum(s["stage"]=="verified" for s in slots)
    counts=Counter(p["state"] for p in rows)
    repeat=sum(s["stage"]=="repeat" for s in slots)
    holds=len(slots)-a-repeat
    availability=f"{v} of {a}" if a else "No estimate"
    result=("Every assigned 60¢ case counts, including refusals, timeouts and missing results."
            if a else "No cases were assigned. Availability cannot be estimated.")
    style=(HERE/"style.css").read_text(encoding="utf8")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>Pip · 60¢ public study · Synthetic preview only</title>
<style>{style}</style>
</head>
<body>
<header>
  <div class="brand"><strong>Pip</strong><span>60¢ study</span></div>
  <nav aria-label="Research reports"><a href="Lab.html">Lab</a><a href="NativeTest.html">Simulated costs</a><a href="Roadmap.html">Roadmap</a></nav>
</header>
<main>
  <div class="warning"><b>Synthetic preview only</b><span>Invented examples · No public results</span></div>
  <section class="hero" aria-labelledby="headline">
    <div>
      <p class="stamp">Order only · {CLOSURES[data["closure"]]}</p>
      <h1 id="headline">Could a 60¢ check get both prices?</h1>
      <p>The public study asks for an indicative entry price at exactly 60¢, then a resale price for the full minimum quantity. Both must pass review on time.</p>
    </div>
    <div class="score">
      <h2>Verified pairs per assignment</h2>
      <strong id="availability">{availability}</strong>
      <p>{result}</p>
    </div>
  </section>
  <section class="panel" aria-labelledby="record">
    <div class="heading"><h2 id="record">All 12 original positions</h2><p id="reason">{reasons(slots,a)}</p></div>
    <dl>
      <div><dt>Assigned</dt><dd id="assigned">{a}</dd></div>
      <div><dt>Verified pairs</dt><dd id="verified">{v}</dd></div>
      <div><dt>Held before assignment</dt><dd id="held">{holds}</dd></div>
      <div><dt>Repeats</dt><dd id="repeats">{repeat}</dd></div>
      <div><dt>Partial screens</dt><dd id="partial">{counts['partial']}</dd></div>
      <div><dt>Missing screens</dt><dd id="unseen">{counts['missing']}</dd></div>
    </dl>
    <p class="how">Each column keeps the original slot. Repeat picks, screening holds and sizing holds received no assignment. Entry, resale and review rows count even when a price fails.</p>
    <table aria-label="Original screens and up to three slots each">
      <thead><tr><th scope="col">Screen</th><th scope="col">Slot 1</th><th scope="col">Slot 2</th><th scope="col">Slot 3</th></tr></thead>
      <tbody>
{table(rows)}
      </tbody>
    </table>
    <p class="note">Partial screens have incomplete source coverage. “No pick” means the slot was empty. “Unknown” means its record is unavailable. No position is refilled.</p>
  </section>
  {matched(rows)}
  <section class="limits" aria-label="Study limits">
    <div><h2>Why 60¢?</h2><p>The $8 plan assumes $7.40 in cash. The public check uses Jupiter Order at 0.74% tolerance each way. It excludes 40¢ and 80¢ and keeps the original size.</p></div>
    <div><h2>Separate evidence</h2><p>The earlier $10 comparison used 50¢ and 75¢. The offline 60¢ examples used invented prices. Neither supplies a public result for this study.</p></div>
    <div><h2>Indicative prices only</h2><p>Actual fees, setup and funded outcomes remain unknown. A pair cannot establish execution or profit. This adds no market credit or paper sales.</p></div>
  </section>
</main>
<footer><span>Synthetic preview · No public observations</span><span>No wallet access or trades.</span></footer>
</body>
</html>
"""
