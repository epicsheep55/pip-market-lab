"""Read-only scoring worker. Public event fields and held units never leave RAM."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "creative_pools"
NEXT = HERE.parent / "pools_later"
sys.path.insert(0, str(HERE))
import ranker
import moves

PINS = {
    HERE / "Plan.md": "45ed5da7b0a9c17406d8f4e7723cc91c554e31e43d9e8e4065130a1d868e5384",
    OLD / "Handoff.json": "1f1653dfdc63f9d03d7647e1f539dab3539ea8c5c6947fed1299e1e9bcf9c24f",
    NEXT / "Handoff.json": "34f616cc2698a211e08174979ed234b16ab9e7b076fcfd19324649b2bae82660",
}
OFFSETS = {"original": 0, "shifted": 1380}
MARKS = {"opening": (104220000, 104310000), "late": (105280000, 105260000)}
RANKINGS = ("activity", "pressure")


def immutable():
    for path, pin in PINS.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == pin
    for folder in (OLD, NEXT):
        previous = json.loads((folder / "Handoff.json").read_bytes())
        for name, pin in previous["files"].items():
            path = (folder / name).resolve()
            assert path.is_relative_to(folder) and hashlib.sha256(path.read_bytes()).hexdigest() == pin


def historical_code():
    immutable()
    sys.path.insert(0, str(NEXT))
    import later
    assert later.freeze("verify") == "e74f0ed32cf1224b40cfa3815389764f21b54d760ffbb3d5f5b1e5375d57f23e"
    return later


class Window:
    def __init__(self, label, sample, base, bars, reader, earlier):
        self.start = base + OFFSETS[label]
        self.cutoff = self.start + 300
        self.end = self.cutoff + 5 + 16 * 60
        assert base <= self.start < self.cutoff < self.end <= base + 2700
        self.reader = reader
        self.m = reader.m
        self.marks = [bars[self.cutoff + 60 * j] for j in range(16)]
        assert self.marks[0] == MARKS[sample][int(label == "shifted")]
        self.previous_run = earlier.read((OLD if label == "original" else NEXT) / (sample + ".json"))
        self.admission = earlier.p.admission(self.marks[0])
        assert self.admission == self.previous_run["admission"]
        assert not self.admission["minimum_fits"] and not self.admission["ticket_fits"]
        self.books = {}
        self.roster = None
        self.previous = {}
        self.cells = {}

    def precheck(self, previous, newest):
        view = self.reader.observation(previous, newest)
        if not isinstance(view, self.m.Snapshot):
            return "pair_" + view
        status, lot = self.m.entry(view, moves.FACE, self.marks[0], 75)
        if status != "priced":
            return "entry_" + status
        status, _ = self.m.liquidation(view, lot, self.marks[0], 75)
        return "priced" if status == "priced" else "reverse_" + status

    def close_selection(self):
        if self.roster is not None:
            return
        self.roster = ranker.choose(self.books, self.precheck)
        prior = self.previous_run["context"]
        assert self.roster["screening"]["visible"] == prior["visible"]
        assert len(self.roster["active"]) == prior["all_five"]
        for name in self.roster["active"]:
            self.previous[name] = self.books[name].last
            self.cells[name] = {}

    def observe(self, event, current):
        assert self.start <= event.ts < self.end
        key = event.pool
        if event.ts < self.cutoff:
            assert self.roster is None
            if key not in self.books:
                self.books[key] = ranker.Book(event.mint)
            book = self.books[key]
            assert event.mint == book.asset
            book.add((event.ts - self.start) // 60, event.slot, event.side, event.token_2022, current)
            return
        self.close_selection()
        if key not in self.previous:
            return
        assert self.books[key].asset == event.mint
        j = (event.ts - self.cutoff - 5) // 60
        if 0 <= j < 16 and j not in self.cells[key]:
            self.cells[key][j] = event.ts, self.reader.observation(self.previous[key], current)
        self.previous[key] = current

    def selected(self, series, method):
        rows = [dict(rank=i, modern=self.books[name].modern, records=series[name])
                for i, name in enumerate(self.roster["entrants"][method], 1)]
        while len(rows) < 3:
            rows.append(dict(rank=len(rows)+1, modern=False, records=[(None, "not_selected")]*16))
        return rows

    def report(self, earlier):
        self.close_selection()
        series = {k: [cells.get(j, (None, "absent")) for j in range(16)]
                  for k, cells in self.cells.items()}
        # Validate both the selected ranks and every previously published baseline outcome.
        old_rows = self.selected(series, "archive")
        prior = profiles(earlier, old_rows, self.marks, self.m)
        assert prior == self.previous_run["conditional"]
        selected = {}
        for method in RANKINGS:
            rows = self.selected(series, method)
            comparison = profiles(earlier, rows, self.marks, self.m)
            dated = [earlier.dated(rows, self.m, self.marks[0], cut, rate)
                     for cut in (75, 150) for rate in (5080, 2575)]
            for case in dated:
                if case["rate"] == 5080:
                    assert case["bought"] == 0
                else:
                    new = next(q for q in comparison if q["setup"] == "new"
                               and q["haircut_bps"] == case["haircut_bps"])
                    assert case["bought"] == new["cases"][0]["clock"]["ledger"]["entries"]
            reversals = [earlier.immediate(row, self.m, self.marks[0], cut, comparison)
                         for cut in (75, 150) for row in rows]
            quality = Counter("usable" if isinstance(view, self.m.Snapshot) else view
                              for row in rows for _, view in row["records"])
            ranks = [dict(rank=i, activity_rank=self.roster["eligible"].index(key)+1,
                          pressure_rank=self.roster["by_pressure"].index(key)+1,
                          positive_pressure=self.roster["scores"][key] > 0)
                     for i, key in enumerate(self.roster["entrants"][method], 1)]
            assert sum(quality.values()) == 48
            selected[method] = dict(quality=dict(quality), ranks=ranks, conditional=comparison,
                                    immediate=reversals, dated=dated)
        hindsight = {str(cut): moves.evaluate(self.roster, series, self.marks, self.m, cut)
                     for cut in (75, 150)}
        return dict(admission=self.admission, admitted=0, cash=8_000_000,
                    screening=self.roster["screening"], original_ledger_reproduced=True,
                    moves=hindsight, portfolios=selected)

    def local_members(self):
        self.close_selection()
        candidates = dict(self.roster["entrants"], eligible=self.roster["eligible"])
        return {key: (group, [self.books[k].asset for k in group]) for key, group in candidates.items()}


def profiles(earlier, rows, marks, m):
    return [earlier.settle(rows, marks, m, setup, cut)
            for cut in (75, 150) for setup in ("new", "reuse")]


def read_projection(sample, earlier, only_members=False):
    stream, counts, parse, previous, base, _, reader = earlier.inputs(sample)
    assert earlier.SOURCES[sample] == base
    import track_v2
    bars = track_v2.bars()
    windows = {key: Window(key, sample, base, bars, reader, earlier) for key in OFFSETS}
    first, last = windows["original"], windows["shifted"]
    assert last.start - first.end == 115 and base + 2700 - last.end == 55
    filters, tags = Counter(), Counter()
    prior_time = base
    for item, detail in stream:
        assert prior_time <= item.ts < base + 2700
        prior_time = item.ts
        if only_members and item.ts >= last.cutoff:
            break
        status = reader.past.canon(item, detail)
        filters[status] += 1
        if status != "kept":
            continue
        event = parse(item, detail)
        tags[event["tag"]] += 1
        block = last if item.ts >= last.start else first
        if block.start <= item.ts < (block.cutoff if only_members else block.end):
            block.observe(item, event)
    stream.close()
    if only_members:
        return {name: block.local_members() for name, block in windows.items()}
    assert dict(tags) == previous["summary"]["all_labels"]
    if sample == "opening":
        assert previous["events"] == dict(counts) and previous["filters"] == dict(filters)
    else:
        assert counts["attempts"] == sum(filters.values())
    return dict(sample=sample, archive_labels_matched=True,
                periods={label: block.report(earlier) for label, block in windows.items()})


def overlap(earlier):
    data = {sample: read_projection(sample, earlier, True) for sample in ("late", "opening")}
    result = {}
    for field, index in (("pools", 0), ("assets", 1)):
        roster, report = {}, {}
        for ranking in ("archive", "activity", "pressure", "eligible"):
            groups = [data[s][k][ranking][index] for s in ("opening", "late") for k in OFFSETS]
            counts = Counter(member for names in groups for member in names)
            roster[ranking] = set(counts)
            report[ranking] = dict(selections=sum(counts.values()), unique=len(counts),
                                   repeated_starts=sum(counts.values())-len(counts),
                                   distinct_repeated=sum(n > 1 for n in counts.values()),
                                   by_window=[len(group) for group in groups])
        assert report["archive"]["selections"] == 12 and report["archive"]["unique"] == 9
        report["shared_over_date"] = len(roster["activity"] & roster["pressure"])
        report["either_ranking"] = len(roster["activity"] | roster["pressure"])
        result[field] = report
    return result


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.no_site or not sys.flags.isolated or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or len(sys.argv) != 2
            or sys.argv[1] not in ("opening", "late", "overlap")):
        raise SystemExit("Use the staged reproduction driver")
    try:
        earlier = historical_code()
        mode = sys.argv[1]
        data = overlap(earlier) if mode == "overlap" else read_projection(mode, earlier)
        immutable()
        print(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False))
    except Exception as error:
        # Never emit event contents from a failed historical check.
        trace = error.__traceback__
        while trace is not None:
            print(Path(trace.tb_frame.f_code.co_filename).name, trace.tb_lineno, file=sys.stderr)
            trace = trace.tb_next
        raise SystemExit(type(error).__name__) from None
