'use strict';
// Pure local estimates. All comparisons use integer units to preserve sub-cent boundaries.
const unit = 1_000_000_000n, base = unit * unit, cent = base / 100n;
const FIXED = 'fixed', BALANCE = 'balance_no_pause';
const denominations = {available: 8, debit: 8, cash: 6, gas: 9, test: 6, solPrice: 8,
  cashFee: 6, gasFee: 9, cashMin: 6, gasMin: 9, cashPrice: 8};
const min = (a,b) => a < b ? a : b;
const max = (a,b) => a > b ? a : b;
const ceil = (value,divisor) => (value + divisor - 1n) / divisor;

function parseUnits(s, places) {
  if (typeof s !== 'string' || !/^(?:\d{1,6}(?:\.\d{1,9})?|\.\d{1,9})$/.test(s.trim())) return null;
  const [whole, part=''] = s.trim().split('.');
  return part.length <= places ? BigInt(whole || '0')*unit + BigInt(part.padEnd(9,'0')) : null;
}

function usd(value, down=false) {
  const magnitude = value < 0n ? -value : value;
  const cents = (magnitude + (down ? 0n : cent/2n)) / cent;
  if (magnitude && !cents) return value < 0n ? 'Short by < $0.01' : '< $0.01';
  return (value < 0n ? '−$' : '$') + String(cents/100n) + '.' + String(cents%100n).padStart(2,'0');
}

// Preserve fixed-profile callers. The page selects the balance profile explicitly.
function evaluateFunding(raw, mode=FIXED) {
  if (mode !== FIXED && mode !== BALANCE)
    return {invalid:[], reasons:['Choose a supported sizing option.']};
  const v = {}, invalid = [], reasons = [];
  for (const [key,places] of Object.entries(denominations)) {
    const x = parseUnits(raw[key],places);
    if (x===null || (x===0n && !['test','cashFee','gasFee'].includes(key))) invalid.push(key);
    v[key] = x;
  }
  if (invalid.length) return {invalid,reasons:['Enter valid positive amounts using a decimal point. Fees and the optional test may be zero.']};

  const balance = mode === BALANCE, numberOfSends = v.test>0n ? 2n : 1n;
  const cap = 10n*base, floor = 850n*cent, available = min(v.available*unit,cap);
  const gross = v.cash*v.cashPrice + v.gas*v.solPrice;
  const paid = v.debit*unit, spend = max(paid,gross);
  // The full debit already includes fees. Count each withdrawal exactly once.
  const fees = numberOfSends*v.cashFee*v.cashPrice + v.gasFee*v.solPrice;
  const extra = spend-gross, spare = available-spend;
  const upperBound = max(0n,available-fees-extra);
  const reserve = v.solPrice*5_050_000n;
  const summary = {mode,invalid,reasons,available,spend,fees,extra,upperBound,spare,
    overspent:spare<0n,numberOfSends,reserve};
  if (spend>cap) reasons.push('Total cost or gross withdrawal value exceeds $10. Check the full conversion and transfer costs.');
  if (available<cap && spend>available) reasons.push('The estimated cost exceeds your available amount.');
  if (paid<gross) reasons.push('The cost entered is lower than the market value of the amounts withdrawn. Check the prices and the full debit.');
  if (!balance && available-fees<floor) reasons.push('Withdrawal fees alone would leave less than $8.50 from your spending limit.');
  if (v.cashPrice<995_000_000n || v.cashPrice>1_005_000_000n)
    reasons.push('USDC is outside the allowed $0.995 to $1.005 range.');
  if (v.solPrice<unit/100n || v.solPrice>100_000n*unit)
    reasons.push('The SOL price must be within the supported USD range of $0.01 to $100,000.');

  const left = v.cash-v.test;
  const badTest = v.test>0n && (v.test<v.cashMin || v.test<=v.cashFee);
  const badSend = left<v.cashMin || left<=v.cashFee;
  const badGas = v.gas<v.gasMin || v.gas<=v.gasFee;
  if (badTest) reasons.push('The USDC test is below the withdrawal minimum or cannot cover its fee.');
  if (badSend) reasons.push('The remaining USDC send is below the minimum or cannot cover its fee.');
  if (badGas) reasons.push('The SOL send is below its minimum or cannot cover its fee.');
  if (badTest || badSend || badGas) return summary;

  const cash = v.cash-numberOfSends*v.cashFee, gas = v.gas-v.gasFee;
  const marked = cash*v.cashPrice + gas*v.solPrice;
  const nominal = cash*unit + gas*v.solPrice;
  const cushion = balance ? null : min(marked,nominal)-floor;
  if (gas<unit/100n) reasons.push('Less than 0.01 SOL would arrive after fees.');
  if (marked>cap || nominal>cap) reasons.push('The wallet would exceed its $10 limit after valuing USDC and SOL.');
  if (!balance && cushion<0n) reasons.push('The estimated balance would be below the $8.50 floor using the lower of the market price and $1 per USDC.');
  if (!balance && cushion===0n) reasons.push('The balance is exactly at the floor. Even a small cost or price movement could halt trading.');

  // First confirmed principal uses the actual USDC mark and the value of SOL.
  // Round both sides toward the permitted range, matching core.limits.
  const minimum = balance ? ceil(marked,20n*cent)*cent : 50n*cent;
  const maximum = balance ? (marked/(10n*cent))*cent : base;
  const ceiling = min(maximum,marked/10n);
  const room = ceiling-reserve;
  // Six decimals in USDC. The lower mark sets minimum units and the higher
  // mark caps their debit, matching live.admission._amount exactly.
  const rawFloor = ceil(minimum,1000n*min(unit,v.cashPrice));
  const rawCeiling = max(room,0n)/(1000n*max(unit,v.cashPrice));
  const spendable = min(cash*unit,cash*v.cashPrice);
  if (minimum>maximum) reasons.push('The net balance is too small to set an entry range in whole cents.');
  if (spendable<minimum || cash<rawFloor*1000n)
    reasons.push('USDC available for swaps would be below the '+usd(minimum)+' minimum.');
  if (rawCeiling<rawFloor)
    reasons.push('After reserving 0.00505 SOL for network and account costs, the '+usd(minimum)+' minimum entry would exceed the position cap.');
  return {...summary,gas,cash,marked,nominal,cushion,minimum,maximum,ceiling,rawFloor,rawCeiling};
}

function showFunding() {
  const $ = id => document.getElementById(id);
  const raw = {}, keys = Object.keys(denominations);
  for (const key of keys) raw[key] = $(key).value;
  const balance = $('balance').checked;
  const r = evaluateFunding(raw,balance ? BALANCE : FIXED);
  const over = Boolean(r.overspent), valid = r.marked !== undefined && !over;
  const priced = r.available !== undefined;
  const estimated = valid && r.maximum>=r.minimum && r.nominal<=10n*base;
  const quantity = n => String(n/unit)+'.'+String(n%unit).padStart(9,'0').replace(/0+$/,'').padEnd(2,'0');

  $('profileHelp').textContent = balance
    ? 'Pip sizes entries at 5% to 10% of the first confirmed wallet value after fees. Each position has its own stop rules. There is no account-wide drawdown pause.'
    : 'Fixed limits require at least $8.50. Below that floor, the account pauses for at least 24 hours. Entries start at $0.50 and cost up to $1 or 10% of equity, whichever is lower.';
  $('kind').textContent = keys.every(k=>raw[k]===$(k).defaultValue) ? 'Example' : 'Your estimate';
  for (const key of keys) $(key).setAttribute('aria-invalid',String(r.invalid.includes(key)));

  // A requested withdrawal above the budget cannot be shown as receivable.
  $('result').classList.toggle('over',over);
  $('resultTitle').textContent = over ? 'At most after costs' : 'Estimated receipt';
  $('equity').textContent = over ? usd(r.upperBound,true) : valid ? usd(r.marked) : '—';
  $('range').textContent = over ? 'Over budget · Requested transfers do not fit'
    : balance ? 'Wallet limit $10.00 · No account pause' : 'Wallet range $8.50 to $10.00';
  $('limit').textContent = priced ? usd(r.available,true) : '—';
  $('fees').textContent = priced ? usd(r.fees) : '—';
  $('extra').textContent = priced ? usd(r.extra) : '—';
  $('netCash').textContent = valid ? quantity(r.cash)+' USDC' : '—';
  $('netGas').textContent = valid ? quantity(r.gas)+' SOL' : '—';
  $('spareLabel').textContent = over ? 'Amount over limit' : 'Left in your spending limit';
  $('spare').textContent = priced ? usd(over ? -r.spare : r.spare) : '—';
  $('cushionLabel').textContent = balance ? 'Account drawdown' : 'Above the $8.50 floor';
  $('cushion').textContent = balance ? 'No account pause' : valid ? usd(r.cushion) : '—';
  $('minimum').textContent = estimated ? usd(r.minimum) : '—';
  $('order').textContent = estimated ? usd(r.ceiling,true) : '—';
  $('reserve').textContent = priced ? usd(r.reserve) : '—';
  $('floorMarker').hidden = balance || over;
  const amount = over ? r.upperBound : valid ? r.marked : 0n;
  $('fill').style.width = Math.max(0,Math.min(100,Number(amount)/1e17))+'%';
  const warning = Boolean(r.reasons.length);
  $('outcome').classList.toggle('warn',warning);
  $('headline').textContent = over ? 'Reduce the amounts' : warning ? 'Check these amounts' : 'Within the estimated limits';
  const list = warning ? [...r.reasons] : [
    'Check the final amounts, fees and network in your exchange preview.',
    balance
      ? 'If the reserve would reduce a larger entry approved by the agents, Pip checks current rent for two token accounts plus a 0.00005 SOL network fee allowance. The same cap applies.'
      : 'The full reserve counts toward the position cap.',
    'Funding can fit even if Pip rejects every trade.'];
  if (over) list.unshift('The upper bound deducts the entered fees and extra costs from your spending limit. Recalculate with smaller withdrawals and current minimums.');
  $('reasons').replaceChildren(...list.map(text=>{ const li=document.createElement('li'); li.textContent=text; return li; }));
}
if (typeof document!=='undefined') {
  for (const key of Object.keys(denominations)) document.getElementById(key).addEventListener('input',showFunding);
  for (const mode of ['balance','fixed']) document.getElementById(mode).addEventListener('change',showFunding);
  document.getElementById('reset').addEventListener('click',()=>{
    for (const key of Object.keys(denominations)) {
      const el=document.getElementById(key);
      el.value=el.defaultValue;
    }
    document.getElementById('balance').checked=true;
    showFunding();
  });
  showFunding();
}
if (typeof module!=='undefined') module.exports={evaluateFunding,parseUnits,FIXED,BALANCE};
