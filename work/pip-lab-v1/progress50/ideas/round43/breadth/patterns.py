"""Independent finite check of a six-review sweep under ten cutoff placements."""
from itertools import product
from pathlib import Path
import runpy


def run():
    project = runpy.run_path(str(Path(__file__).with_name("extract.py")))["project"]
    count = 0
    for names in product(("", "BTC", "ETH"), repeat=6):
        lookup = {i * 21600: s for i, s in enumerate((*names, "", "", ""))}
        for last in (25, 26, 48, 49, 50, 55, 60, 78, 79, 80):
            grid, stats = project(lookup, last * 3600)
            wanted = set()
            for i, x in enumerate(names):
                if not x or last - i * 6 <= 25:
                    continue
                also = i + 3 < len(names) and names[i + 3] == x and last - i * 6 > 49
                wanted.add((x, i * 6 - 1))
                wanted.update((x, i * 6 + j) for j in range(1, 50 if also else 26))
            assert wanted == {(s, t // 3600) for s, times in grid.items() for t in times}
            assert stats["unique"] == len(wanted)
            count += 1
    assert count == 7290
    print(count, "calendar checks passed")


if __name__ == "__main__":
    run()
