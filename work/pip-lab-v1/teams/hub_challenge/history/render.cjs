'use strict'
// Read the rendered controls, text and SVG. All expected amounts come from the
// external ledgers in check.py. Do not read application bindings or call its functions.
const {withBrowser, local, target, assert} = require('../../profit_review/browser.cjs')
const [file, pin] = process.argv.slice(2)
const test = target(file, pin)

async function observe(page) {
  const menu = id => page.locator('#' + id).evaluate(e => Array.from(e.options, o => [o.value, o.label]))
  const studies = await menu('study')
  const readings = []
  assert.equal(studies.length, 7)
  await page.locator('#compare .notes summary').click()
  for (const [id] of studies) {
    await page.selectOption('#study', id)
    const paths = await menu('one')
    assert.deepEqual(await menu('two'), paths)
    const dates = await menu('date')
    const n = dates.length
    assert([78,114,126].includes(n) && paths.length <= 14)
    const initial = await page.evaluate(() => ['one','two','month','date'].map(id => document.getElementById(id).value))
    // Real keyboard and form actions at the first/last months, first available
    // trailing year and the preceding month with no complete year.
    const probes = []
    const probe = async () => probes.push(await page.evaluate(() =>
      ['month','date','oneRead','twoRead','yearRead','yearGap'].map(id => {
        const e = document.getElementById(id)
        return e.value ?? e.innerText
      })))
    await probe()
    await page.locator('#month').press('Home')
    await probe()
    await page.selectOption('#date','10')
    await probe()
    await page.locator('#next').click()
    await probe()
    await page.locator('#prev').click()
    await probe()
    await page.locator('#month').press('End')
    await probe()
    const swaps = []
    for (const side of ['one','two']) {
      await page.selectOption('#'+side, paths[1][0])
      swaps.push(await page.evaluate(() => ['one','two'].map(id => document.getElementById(id).value)))
    }
    const pairs = []
    for (let k = 0; k < paths.length; ++k) {
      await page.selectOption('#one',paths[k][0])
      const rendered = await page.evaluate(() => {
        const el = id => document.getElementById(id)
        const read = id => el(id).textContent.trim().replace(/\s+/g,' ')
        const table = id => Array.from(el(id).rows, row => Array.from(row.cells,c=>c.textContent.trim()))
        const assign = (id,key) => {
          el(id).value = key
          el(id).dispatchEvent(new Event('change',{bubbles:true}))
        }
        const nodes = (selector,fn) => Array.from(el('paths').querySelectorAll(selector),fn)
        const attributes = (e,keys) => keys.map(k => +e.getAttribute(k))
        const graph = () => ({
          axis:nodes('line:not(#cross)', e=>attributes(e,['x1','x2','y1','y2'])),
          labels:nodes('text', e=>[e.textContent,...attributes(e,['x','y'])]),
          lines:nodes('path[fill="none"]',e=>[e.getAttribute('stroke'),e.getAttribute('d')]),
          marks:['markA','markB'].map(id=>el(id).getAttribute('fill'))
        })
        const readings = []
        for (const target of Array.from(el('two').options, e => e.value)) {
          if (target === el('one').value) continue
          assign('two',target)
          if (el('two').value !== target) throw new Error('Comparison option ignored')
          const main = ['runDates','end','gain','average','ratio','drop','loss','edge','alternate',
            'firstLabel','secondLabel','why','mainNote','compNote','caution']
          const point = ['oneRead','twoRead','monthOne','monthTwo','yearRead','yearGap','needed','needGap','description']
          const series = {
            keys:[el('one').value,el('two').value],
            summary:Object.fromEntries(main.map(id => [id,read(id)])),
            risk:table('compTable'), annual:table('annual'),
            controls:['min','max','step'].map(field=>el('month')[field]),
            samples:[]
          }
          for (const id of [...main,...point,'compTable','annual','paths']) {
            const e = el(id)
            if (!e.getClientRects().length || getComputedStyle(e).visibility !== 'visible') {
              throw new Error('Invisible result ' + id)
            }
          }
          series.normal = graph()
          const dates = Array.from(el('date').options,e=>e.value)
          for (const i of dates) {
            assign('date',i)
            series.samples.push([
              el('month').value, el('date').value, el('month').getAttribute('aria-valuetext'),
              el('prev').disabled, el('next').disabled, ...point.map(read),
              ...attributes(el('markA'),['cx','cy']),...attributes(el('markB'),['cx','cy']),
              ...attributes(el('cross'),['x1','x2'])
            ])
          }
          const before = point.map(read).join('|')
          el('onTarget').click()
          series.goal = graph()
          if (before !== point.map(read).join('|')) throw new Error('Goal toggle altered the reading')
          el('onTarget').click()
          if (el('onTarget').checked) throw new Error('Goal toggle failed')
          readings.push(series)
        }
        return readings
      })
      pairs.push(...rendered)
    }
    readings.push({id,paths,dates,initial,probes,swaps,pairs})
    await page.selectOption('#date','1')
  }
  return {studies,readings}
}

withBrowser(async browser => {
  const records = await local(browser, test, 1366, 910, observe)
  process.stdout.write(JSON.stringify({browser:browser.version(),...records}))
}).catch(error=>{console.error(error); process.exitCode=1})
