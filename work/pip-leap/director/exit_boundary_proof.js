// Exhaustive independent integer arithmetic for the modeled opening stop.
function enumerate() {
  const result = []
  for (const deposit of [0n, 767350n, 1521825n]) for (const stress of [false, true]) {
    const numerator = 9680325452380952n * (stress ? 99n : 100n)
    const denominator = 1000000000000000000n
    const fee = 306450000n
    const fixed = fee + 6129n * deposit
    const bands = []
    const maximum = (82000000000n - fixed) / 100000n
    for (let p = 420000n; p <= maximum; p++) {
      const gross = numerator * p / denominator
      const stops = (gross * 100000n - fee) * 20n <= (p * 100000n + fixed) * 17n
      if (!bands.length || bands.at(-1)[2] !== stops) bands.push([Number(p), Number(p), stops])
      else bands.at(-1)[1] = Number(p)
    }
    result.push([Number(deposit), stress, Number(maximum - 419999n), bands])
  }
  return result
}
