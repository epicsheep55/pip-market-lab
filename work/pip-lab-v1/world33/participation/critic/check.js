// Pure fictional controls. No imports, runtime services or displayed values.
function challenge(calculate) {
  'use strict'
  const seed = {sales:'300', pool:'10', share:'20', principal:'50', entry:'1',
                collect:'2', cap:'65', delay:'2', stop:'none'}
  const errors = []
  let count = 0
  function invalid(name, input) {
    ++count
    try {
      calculate(input)
      errors.push(name + ' accepted')
    } catch (e) {
      if (!e || !['TypeError','RangeError'].includes(e.name)) errors.push(name + ' wrong exception')
    }
  }
  // In the supported input domain, cents times three 4-place factors
  // have at most fourteen fractional decimal places. Retain every digit.
  const scale = 10n ** 14n
  const factor = 10000n
  function hundredths(text) {
    const [integer, fraction = ''] = text.split('.')
    return 100n * BigInt(integer) + BigInt(fraction.padEnd(2, '0'))
  }
  const usd = text => hundredths(text) * (scale / 100n)
  function decimal(value) {
    const n = value < 0n ? -value : value
    const tail = (n % scale).toString().padStart(14, '0').replace(/0+$/, '')
    return (value < 0n ? '-' : '') + (n / scale).toString() + (tail ? '.' + tail : '')
  }
  function valid(name, changes) {
    ++count
    const x = {...seed, ...changes}
    const group = usd(x.sales) * hundredths(x.pool) / factor
    const individual = group * hundredths(x.share) / factor
    const outlay = usd(x.principal) * (factor + hundredths(x.entry)) / factor
    const cap = usd(x.cap)
    const last = x.stop === 'none' ? 12 : Number(x.stop) - 1
    const collection = hundredths(x.collect)
    const series = []
    let gross, cash, breakEven = null
    // Independent monthly snapshots by counting possible receipts so far.
    for (let m = 1; m <= 12; ++m) {
      const months = BigInt(Math.max(0, Math.min(last, m) - Number(x.delay)))
      const eligible = months * individual
      gross = eligible > cap ? cap : eligible
      cash = gross * (factor - collection) / factor
      series.push(decimal(cash))
      if (breakEven === null && cash >= outlay) breakEven = m
    }
    const face = usd(x.principal)
    const money = {group, individual, outlay, gross, cash, recovered:cash < face ? cash : face,
      profit:cash > outlay ? cash - outlay : 0n, gap:cash < outlay ? outlay - cash : 0n,
      net:cash - outlay, fee:gross - cash, capLeft:cap - gross}
    try {
      const got = calculate(x)
      for (const [key, amount] of Object.entries(money)) {
        if (got[key] !== decimal(amount)) errors.push(name + ' ' + key + ' expected ' + decimal(amount))
      }
      if (got.breakEven !== breakEven) errors.push(name + ' first recovery expected ' + breakEven)
      if (!Array.isArray(got.series) || got.series.length !== 12 ||
          series.some((v, i) => got.series[i] !== v)) errors.push(name + ' monthly path')
    } catch (e) {
      errors.push(name + ' threw ' + (e && e.name))
    }
  }
  for (const bad of [null, undefined, true, [], '300', 300]) invalid('input ' + typeof bad, bad)
  for (const key of Object.keys(seed)) {
    const absent = {...seed}
    delete absent[key]
    invalid('absent ' + key, absent)
    for (const v of [null, true, 1, '', ' 1', '1 ', '1\n', '01', '-1', '+1', '1e0']) {
      invalid(key + ' ' + JSON.stringify(v), {...seed, [key]:v})
    }
  }
  for (const key of ['sales','principal','cap','pool','share','entry','collect']) {
    for (const v of ['0.001', '1.', '.5', 'NaN', 'Infinity', '1,00', '1%', '١']) {
      invalid(key + ' ' + v, {...seed, [key]:v})
    }
  }
  for (const key of ['sales','principal','cap']) {
    invalid('ten digit ' + key, {...seed, [key]:'1000000000'})
  }
  for (const key of ['principal','cap']) invalid('zero ' + key, {...seed, [key]:'0.00'})
  for (const key of ['pool','share','entry','collect']) {
    invalid('over 100 ' + key, {...seed, [key]:'100.01'})
  }
  for (const key of ['entry','collect']) invalid('whole fee ' + key, {...seed, [key]:'100.00'})
  for (const key of ['delay','stop']) {
    for (const v of ['13', '1.0', '1.5']) invalid(key + ' ' + v, {...seed, [key]:v})
  }
  invalid('month zero default', {...seed, stop:'0'})
  invalid('missing default spelling', {...seed, stop:'None'})
  invalid('perk', {...seed, perk:'100000'})
  invalid('invented monthly payment', {...seed, paid:'123'})
  invalid('extra duplicate month keys', {...seed, months:[1,1,3]})
  valid('ordinary', {})
  valid('no sales', {sales:'0.00'})
  valid('zero group', {pool:'0'})
  valid('zero individual', {share:'0'})
  valid('no payment', {stop:'1', delay:'0'})
  valid('all cash deferred', {delay:'12'})
  valid('one receipt', {delay:'11'})
  valid('default on first possible receipt', {delay:'11', stop:'12'})
  valid('default before first possible receipt', {delay:'8', stop:'3'})
  valid('last payment missed', {delay:'0', stop:'12'})
  valid('maximum money', {sales:'999999999.99', pool:'100.00', share:'100',
      principal:'999999999.99', cap:'999999999.99', entry:'99.99', collect:'99.99', delay:'0'})
  valid('smallest net receipt', {sales:'0.01', pool:'0.01', share:'0.01', collect:'99.99',
      principal:'0.01', cap:'0.01', entry:'0', delay:'11'})
  const direct = {sales:'0.01', pool:'100', share:'100', entry:'0', collect:'0',
                  principal:'0.01', cap:'1', delay:'0'}
  for (const pool of ['49.99', '50', '50.01']) valid('half cent ' + pool, {...direct, pool, stop:'2'})
  for (const pool of ['49.99', '50', '50.01']) valid('two receipts ' + pool, {...direct, pool, stop:'3'})
  valid('face only', {...direct, entry:'0.01', stop:'2'})
  valid('first receipt restores outlay', direct)
  valid('last receipt restores outlay', {...direct, principal:'0.12'})
  valid('last receipt defaults', {...direct, principal:'0.12', stop:'12'})
  for (const cap of ['0.02', '0.03', '0.04']) {
    valid('cap ' + cap, {...direct, cap, collect:'25', stop:'4'})
  }
  valid('clipped despite fee', {...direct, sales:'0.03', cap:'0.05', collect:'50'})
  valid('default after exhaustion', {...direct, sales:'0.03', cap:'0.05', collect:'50', stop:'4'})
  valid('late fractional exhaustion', {...direct, delay:'10', pool:'50.01', cap:'0.01'})
  if (errors.length) throw new Error('Controls ' + count + ' | ' + errors.join(' | '))
  return count
}
