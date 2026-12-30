"""PIP-414. Independent, read-only review of supplied anonymous rows.

Only the frozen study text and an earlier pure schema reader are dependencies.
There is no clock, source reader, price request, trade or promotion here.
"""
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = "36ee8c52c130ff35449d29bde8324f1666f9cfba2a2e072b730e53d2f1a3a084"
READER = "4f2488121a02e6f05d6bdf23f3cf77de54ebdc807a9a10c40155348070acdbe8"
START = int(datetime(2026,12,30,1,0,tzinfo=UTC).timestamp())
END = START + 1800
TARGET = 500_000
FIELDS = ("market migration rug macro veto quote quote_reason impact_kind band side "
          "route_also exit_skipped amount fee back").split()
TRANSITIONS = ("risk", "preliminary", "quote", "approved")


def _need(test, why):
    if not test:
        raise ValueError(why)


def _pin(name, expected):
    file=ROOT/name
    _need(file.is_file() and file.resolve()==file, "fixed dependency unavailable")
    data=file.read_bytes()
    _need(sha256(data).hexdigest()==expected, "dependency changed")
    return data


def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,
                      separators=(",",":")).encode("utf8")


def decode(raw):
    """Keep original clock precision and reject repeated JSON members."""
    _need(type(raw) is bytes, "expected immutable UTF-8 bytes")

    def record(pairs):
        result=dict(pairs)
        _need(len(result)==len(pairs), "duplicate key")
        return result

    def invalid(_):
        raise ValueError("nonfinite JSON number")

    try:
        return json.loads(raw.decode("utf8"), object_pairs_hook=record,
                          parse_float=Decimal,parse_constant=invalid)
    except RecursionError:
        raise ValueError("invalid nesting") from None


def _stamp(x):
    _need(type(x) in (int,float,Decimal), "invalid time type")
    number=Decimal(str(x))
    _need(number.is_finite() and 0<=number<=10**20 and -28<=number.as_tuple().exponent<=20,
          "unrepresentable time")
    return Fraction(number)


def _text(t):
    with localcontext() as ctx:
        ctx.prec=64
        s=format(Decimal(t.numerator)/Decimal(t.denominator),"f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _parser():
    _pin("steps/amounts/Plan.md",PLAN)
    path="evidence/round36/second.py"
    # Reuse only pinned type, vocabulary, vote, amount and 90-second checks.
    # Never call its previous study, open an earlier projection or read a result.
    lib={"__file__":str(ROOT/path),"__name__":"_sealed_row_shape"}
    exec(compile(_pin(path,READER),str(ROOT/path),"exec"),lib)
    lib.update(START=START, END=END, _time=_stamp)
    return lib["_shape"]


def _measure(rows):
    _need(type(rows) is list and bool(rows),"missing reviews")
    parse=_parser()
    observations=[]
    ordinals,assets,owners,seen=set(),set(),{},set()
    previous_time,previous_cycle=START,0
    for i,r in enumerate(rows):
        at,verified,preliminary,approved,amounts=parse(r,i)
        asset,pool,cycle=r["asset"],r["pool"],r["cycle"]
        _need(at>=previous_time and cycle>=previous_cycle,"original order")
        _need((asset,cycle) not in seen,"duplicate observation")
        seen.add((asset,cycle))
        for value in (asset,pool):
            _need(value in ordinals or value==len(ordinals)+1,"local numbering")
            ordinals.add(value)
        _need(asset not in owners and pool not in assets and owners.setdefault(pool,asset)==asset,
              "inconsistent market identity")
        assets.add(asset)
        previous_time,previous_cycle=at,cycle
        risk=r["rug"] and r["macro"] and not r["veto"]
        _need(approved==(preliminary and risk) and r["quote"]==(amounts is not None),
              "qualification mismatch")
        observations.append(dict(i=i,at=at,key=(asset,pool),principal=r["principal"],
                                 evidence_at=None if r["migration_at"] is None else _stamp(r["migration_at"]),
                                 market=verified,preliminary=preliminary,risk=risk,approved=approved,
                                 preliminary_usable=preliminary and r["quote"],
                                 **{k:r[k] for k in FIELDS[1:]}))
    start_gap=observations[0]["at"]-START
    end_gap=END-observations[-1]["at"]
    gap=max((b["at"]-a["at"] for a,b in zip(observations,observations[1:])),default=0)
    _need(start_gap<=90 and end_gap<=90 and gap<=120,"uncovered interval")
    coverage=dict(ok=True,start_gap_s=float(start_gap),end_gap_s=float(end_gap),max_gap_s=float(gap))
    return observations, coverage


def _funnel(views):
    criteria=("market","preliminary","quote","preliminary_usable","risk","approved","veto")
    distinct={v["key"] for v in views}
    by_stage={k:len({v["key"] for v in views if v[k]}) for k in criteria}
    counts={k:sum(v[k] for v in views) for k in criteria}
    return dict(rows=len(views),markets=len(distinct),market_sizes=len({(v["key"],v["principal"]) for v in views}),
                **counts,markets_by_stage=by_stage,
                reasons=dict(sorted(Counter(v["quote_reason"] for v in views).items())),
                preliminary_reasons=dict(sorted(Counter(v["quote_reason"] for v in views
                                                       if v["preliminary"]).items())))


def _profile(item):
    return {field:item[field] for field in FIELDS+["preliminary","risk","approved"]}


def _compare(stream):
    # stream belongs to exactly one asset and pool. Discard no original reviews.
    # Stop the comparison at the second target even if no price was usable there.
    first=stream[0]
    _need(first["principal"]==TARGET,"non-target first")
    match=next((j for j in range(1,len(stream)) if stream[j]["principal"]==TARGET),None)
    other=stream[1:match]
    visits=[dict(i=v["i"],principal=v["principal"]) for v in other]
    _need(all(v["principal"]!=TARGET for v in other),"skipped second review")
    result=dict(asset=first["key"][0],pool=first["key"][1],first=first["i"],before=_profile(first),
                next=None,after=None,kind="missing",elapsed_s=None,intervening=[],other_sizes=None,
                trailing_without_return=visits,fields_changed=None,time_only=None,clock_changed=None)
    if match is None:
        return result
    later=stream[match]
    fields=[k for k in FIELDS if first[k]!=later[k]]
    clock=first["evidence_at"]!=later["evidence_at"]
    result.update(next=later["i"],after=_profile(later),kind="switch" if visits else "direct",
                  elapsed_s=_text(later["at"]-first["at"]),intervening=visits,
                  other_sizes=len({v["principal"] for v in visits}),
                  trailing_without_return=[],fields_changed=fields,time_only=clock and not fields,
                  clock_changed=clock)
    return result


def _returns(records):
    _need(all(r["kind"] in ("direct","switch") for r in records),"missing comparison")
    n=len(records)
    transitions={}
    for key in TRANSITIONS:
        t=Counter((r["before"][key],r["after"][key]) for r in records)
        values=dict(gained=t[False,True],lost=t[True,False],both=t[True,True],neither=t[False,False])
        _need(sum(values.values())==n,"transition denominator")
        transitions[key]=dict(**values,any_pass=n-values["neither"],
                              before=values["both"]+values["lost"],after=values["both"]+values["gained"])
    changed=sum(bool(r["fields_changed"]) for r in records)
    clock_only=sum(r["time_only"] for r in records)
    equal=sum(not r["fields_changed"] and not r["clock_changed"] for r in records)
    _need(changed+clock_only+equal==n,"change denominator")
    return dict(markets=n,intervening_visits=sum(len(r["intervening"]) for r in records),
                changed=changed,time_only=clock_only,unchanged=equal,
                changed_counts={k:sum(k in r["fields_changed"] for r in records) for k in FIELDS},
                transitions=transitions)


def calculate(rows):
    """One selection over all reviews, then one matched comparison per target market."""
    observations,coverage=_measure(rows)
    targets=[v for v in observations if v["principal"]==TARGET]
    eligible=[v for v in observations if v["approved"]]
    first=eligible[0] if eligible else None
    streams={}
    for obs in observations:
        key=obs["key"]
        if obs["principal"]==TARGET or key in streams:
            streams.setdefault(key,[]).append(obs)
    pairs=[_compare(stream) for stream in streams.values()]
    direct=[r for r in pairs if r["kind"]=="direct"]
    switched=[r for r in pairs if r["kind"]=="switch"]
    missing=[r for r in pairs if r["kind"]=="missing"]
    all_targets=_funnel(targets)
    _need(len(pairs)==len(direct)+len(switched)+len(missing)==all_targets["markets"],
          "target markets were lost or repeated")
    ids=[n for r in pairs for n in (r["first"],r["next"]) if n is not None]
    _need(len(ids)==len(set(ids)) and all(observations[i]["principal"]==TARGET for i in ids),
          "mixed or duplicate targets")
    comparison=dict(markets=len(pairs),direct=len(direct),switch=len(switched),missing=len(missing),
                    later_target_reviews_not_paired=len(targets)-len(ids),
                    trailing_visits_without_return=sum(len(r["trailing_without_return"]) for r in missing),
                    no_direct=not direct,no_switch=not switched,unresolved=not direct or not switched)
    return dict(coverage=coverage,all=_funnel(observations),exact50=all_targets,
                first=first["i"] if first else None,first_50=bool(first and first["principal"]==TARGET),
                first_usable=bool(first and first["quote"]),qualified=[r["i"] for r in eligible],
                comparison=comparison,fields=FIELDS.copy(),pairs=pairs,
                returns=dict(direct=_returns(direct),switch=_returns(switched),all=_returns(direct+switched)),
                verified_trades=0,official_credit=0,live_authority=False)
