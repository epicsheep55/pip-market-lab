// Test the elapsed-time geometry of the hourly total alone. Pass one array
// of x coordinates per unjoined trace, in rendered CSS pixels or SVG units.
'use strict';
const assert = require('node:assert/strict');
const reference = require('./Recount.json').beebots;

function verifyBreaks(runs, tolerance = 0.51) {
  assert.equal(runs.length, 3, 'The aggregate series must break at both gaps');
  assert.ok(runs.every(run => run.length >= 2 && run.every(Number.isFinite)), 'Invalid vertices');
  const x0 = runs[0][0], width = runs[2].at(-1) - x0;
  assert.ok(width > 0 && tolerance >= 0 && tolerance < width / 100, 'Invalid horizontal scale');
  const [a, b] = reference.gaps;
  const bounds = [[0, a.from_hour], [a.to_hour, b.from_hour], [b.to_hour, reference.slots - 1]];
  const pixel = hour => x0 + hour * width / (reference.slots - 1);
  const check = (value, hour) => assert.ok(Math.abs(value - pixel(hour)) <= tolerance,
    'Elapsed-time mismatch at hour ' + hour);
  for (const [i, run] of runs.entries()) {
    const [start, end] = bounds[i];
    assert.ok(run.every((x, j) => !j || x >= run[j - 1]), 'Backtracking across time');
    check(run[0], start);
    check(run.at(-1), end);
    if (run.length === reference.runs[i]) run.forEach((x, j) => check(x, j + start));
  }
  return {counts: runs.map(run => run.length), fullGrid: runs.every((r, i) => r.length === reference.runs[i])};
}

if (require.main === module) {
  for (const width of [245, 920]) {
    const run = (first, count, duration = 720) =>
      Array.from({length: count}, (_, i) => Math.round(10 * (39 + width * (first + i) / duration)) / 10);
    const good = [run(0, 144), run(158, 478), run(711, 10)];
    assert.equal(verifyBreaks(good).fullGrid, true);
    assert.equal(verifyBreaks(good.map(r => [r[0], r.at(-1)])).fullGrid, false);
    // A single bridge, removal of the first gap only, uniformly spaced marks,
    // and an extra vertex inside the long gap must all fail.
    assert.throws(() => verifyBreaks([good.flat()]), /both gaps/);
    assert.throws(() => verifyBreaks([[...good[0], ...good[1]], good[2]]), /both gaps/);
    assert.throws(() => verifyBreaks([run(0, 144, 631), run(144, 478, 631), run(622, 10, 631)]), /mismatch/);
    assert.throws(() => verifyBreaks([good[0], [...good[1], ...run(675, 1)], good[2]]), /mismatch/);
  }
  console.log('Passed four valid geometries and rejected eight erroneous traces at two widths.');
}
module.exports = {verifyBreaks};
