"""Offline tests for PIP-165 output. No access to the source export."""
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace

C = SimpleNamespace(**runpy.run_path(str(Path(__file__).resolve().with_name('overlap.py'))))


def frame(text):
    return C.parse(','.join(C.FIELDS) + '\n' + text)


class Checks(unittest.TestCase):
    def test_full_mask_set(self):
        samples = [C.Mark(C.FIRST+i*C.STEP, tuple(33300+int(b) for b in mask), 99900+mask.count('1'))
                   for i, mask in enumerate(C.MASKS)]
        groups, peaks, runs = C.combinations(samples)
        self.assertEqual([r['mask'] for r in peaks], C.MASKS)
        self.assertEqual([r['observations'] for r in groups], [1]*8)
        self.assertEqual(len(runs), 8)
        self.assertEqual(groups[0]['equal_999'], 1)
        self.assertEqual(groups[0]['above_999'], 0)

    def test_tied_maxima_and_empty_masks(self):
        samples = [C.Mark(C.FIRST+C.STEP*i, (33400, 33300, 33300), 100000) for i in range(2)]
        groups, peaks, runs = C.combinations(samples)
        self.assertEqual(groups[4]['observations'], 2)
        self.assertEqual(groups[4]['peak_ties'], 2)
        self.assertEqual(groups[4]['equal_1000'], 2)
        self.assertEqual(groups[4]['above_1000'], 0)
        self.assertEqual(len(peaks), 2)
        self.assertEqual(len(runs), 1)
        self.assertEqual(groups[0]['observations'], 0)
        self.assertIsNone(groups[0]['max_net_cents'])

    def test_gap_breaks_run(self):
        samples = [C.Mark(C.FIRST+C.STEP*i, (33300, 33300, 33300), 99900) for i in [0, 2, 3]]
        self.assertEqual([r['observations'] for r in C.combinations(samples)[2]], [1, 2])
        self.assertEqual(C.coverage(samples)['gaps'][0]['absent'], 1)
        self.assertEqual(C.coverage(samples)['absent'], 718)

    def test_residual_changes_classification(self):
        samples = [C.Mark(C.FIRST, (33300, 33300, 33300), 99901)]
        info = C.summary(samples)
        self.assertEqual(info['above_999'], 1)
        self.assertEqual(info['classification_changes'][0]['summed'], 'equal')
        self.assertEqual(info['recorded_peaks'][0]['residual_cents'], 1)

    def test_exact_cents(self):
        self.assertEqual(C.cents('332.9'), 33290)
        for raw in ['', '333.001', 'nan', '333.000', '1e3', ' 333.11']:
            with self.assertRaises(ValueError):
                C.cents(raw)

    def test_bad_clocks(self):
        for stamp in ['2026-09-25T16:00Z','2026-10-25T18:00Z','2026-10-14T09:15Z','2026-09-30 12:00']:
            with self.assertRaises(ValueError):
                frame(f'{stamp},333,333,333,999')
        first = '2026-09-25T17:00Z,333,333,333,999\n'
        later = '2026-09-25T19:00Z,333,333,333,999\n'
        for data in (first+first, later+first):
            with self.assertRaises(ValueError):
                frame(data)

    def test_bad_row(self):
        for data in ['333,333,333','333,333,333,999,0','-1,333,333,998','333,333.004,333,999']:
            with self.assertRaises(ValueError):
                frame(f'2026-09-25T17:00Z,{data}')


if __name__ == '__main__':
    unittest.main()
