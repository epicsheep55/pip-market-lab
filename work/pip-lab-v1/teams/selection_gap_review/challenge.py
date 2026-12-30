"""Second implementation for SOL benchmark amounts plus synthetic stop-order controls."""
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import verify


def synthetic():
    tests = [
        ([(100,100),(105,99),(103,5)], True, (2,"time",1.03)),
        ([(100,100),(105,85),(120,90)], True, (1,"stop",0.85)),
        ([(100,100),(80,70),(120,90)], True, (1,"stop",0.8)),
        ([(100,75),(80,70),(120,90)], True, (0,"stop",0.85)),
        ([(100,75),(80,70),(120,90)], False, (2,"time",1.2)),
        ([(100,75),(0,0),(120,90)], True, None),
        ([(100,100),(0,0),(120,90)], False, None),
        ([(100,100),(99,0),(120,90)], True, None),
        ([(100,100),(99,0),(120,90)], False, (2,"time",1.2)),
        ([(0,0),(99,70),(120,90)], False, None),
        ([(100,100),(99,70),(0,0)], True, None),
        ([(100,100),(105,100),(70,65)], True, (2,"time",0.7)),
    ]
    for prices, stop, expected in tests:
        if verify.exit_projection(prices, use_stop=stop) != expected:
            raise ValueError("stop order, missing data or scheduled exit changed")
    # An original stop and alternative winner can occupy different numbers of hours.
    a = verify.exit_projection([(100,99),(100,85),(70,65)])
    b = verify.exit_projection([(100,99),(99,98),(110,105)])
    if (a,b) != ((1,"stop",0.85),(2,"time",1.1)):
        raise ValueError("copied stop hour")
    return len(tests) + 1


def recompute(doc):
    paths, lines, fields = 0, 0, 0
    for basket, outcomes in doc["paths"].items():
        base = verify.LAB / "inputs"
        meta = json.loads((base/(basket+".json")).read_bytes())
        data = (base/(basket+".bin")).read_bytes()
        symbol = {"majors":"SOLUSDT", "solana":"SOLUSDC"}[basket]
        offset = meta["symbols"].index(symbol) * meta["hours"]
        # Explicit timestamp map, built separately from the main reader.
        intervals = {meta["start"]+3600*i:unpack_from("<d8xd", data, (offset+i)*56)
                     for i in range(meta["hours"])}
        for key, value in outcomes.items():
            book = json.loads((verify.LAB/f"run01/arm-{key}.json").read_bytes())["books"][basket]
            selected = next(c for c in book["outcomes"] if (c["phase"], c["scenario"]) == ("later","standard"))
            observations = {k:[] for k in ("actual","sol","actual_timed","sol_timed")}
            for _, _, entry, sale, code, size, published, booked, _ in selected["trades"]:
                lines += 1
                origin = intervals[entry][0]
                maturity = entry+book["duration"]*3600
                earlier = range(entry,maturity,3600)
                crossing = min((s for s in earlier if intervals[s][1] <= origin*0.85), default=None)
                multiplier = intervals[maturity][0]/origin if crossing is None else min(0.85, intervals[crossing][0]/origin)

                def independent(r):
                    return int(round(r,12)*size)-size, int(0.996004*size*r)-6200-size

                original = (int(size*published)-size,booked,code=="stop")
                observations["actual"].append(original)
                observations["sol"].append((*independent(multiplier),crossing is not None))
                if code == "time":
                    if maturity != sale:
                        raise ValueError("scheduled exit changed")
                    observations["actual_timed"].append(original)
                    observations["sol_timed"].append((*independent(intervals[sale][0]/origin),False))
            for label, series in observations.items():
                x = value[label]
                expected = dict(trades=len(series), stops=sum(s for _,_,s in series),
                                stopped_net=sum(net for _,net,s in series if s),
                                gross=sum(g for g,_,_ in series), net=sum(n for _,n,_ in series),
                                fixed=len(series)*6200, charges=sum(g-n for g,n,_ in series),
                                variable_and_floor=sum(g-n-6200 for g,n,_ in series))
                if expected != x:
                    raise ValueError("reproduction mismatch")
                fields += len(expected)
            paths += 1
    return dict(paths_checked=paths, closed_bookings_checked=lines, amount_and_count_fields=fields)


if __name__ == "__main__":
    results = verify.calculate()
    packet = (json.dumps(results,indent=2,sort_keys=True)+"\n").encode("ascii")
    if (HERE/"Check.json").read_bytes() != packet:
        raise ValueError("saved output changed")
    proof = recompute(results)
    print(json.dumps(dict(**proof, synthetic_controls=synthetic(), result_sha256=sha256(packet).hexdigest(),
                          challenge_sha256=sha256((HERE/"challenge.py").read_bytes()).hexdigest()),
                     sort_keys=True, indent=2))
