// Run only with phone_link.py --loopback. The synthetic device writes to the test log.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const base = 'http://127.0.0.1:8765'
async function run() {
  const browser = await chromium.launch({channel:'chrome'})
  try {
    const p = await browser.newPage({viewport:{width:1366,height:768}})
    const errors = []
    p.on('pageerror', e=>errors.push(e.message))
    p.setDefaultTimeout(6000)
    await p.route('https://tile.openstreetmap.org/**',r=>r.abort())
    await p.goto(base+'/#overview')
    await p.waitForSelector('#csvLog:enabled')
    await p.click('[data-metres="100"]')
    await p.click('#previewSos')
    await p.click('[data-map="confirmSos"]')
    await p.click('[data-map="ackSos"]')
    await p.getByText('Test SOS acknowledged',{exact:true}).waitFor()
    await p.click('[data-map="stop"]')
    await p.evaluate(()=>window.scrollTo(0,0))
    await p.waitForFunction(()=>document.querySelectorAll('.metric:nth-child(2) circle[fill]').length>=8,null,{timeout:14000})
    if (process.env.SAFENET_SHOTS) await p.screenshot({path:process.env.SAFENET_SHOTS+'/monitor.png'})
    assert.ok(await p.locator('.overview .mapCard').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight))
    await p.selectOption('#feed','device')
    const sample = {timestamp:Date.now()-1000,bpm:70,pulse_raw:2000,gsr_raw:1400,
      temp_c:36.5,activity:'Standing',stress:'Relax'}
    const send = (data, headers={}) => p.request.post(base+'/monitor/sample',{
      data,headers:{'X-SafeNet-Fixture':'1', ...headers}
    })
    assert.equal((await send(sample,{Origin:base})).status(),403)
    assert.equal((await send(sample)).status(),200)
    assert.equal((await send({...sample,timestamp:Date.now(),bpm:90,pulse_raw:2200,
      gsr_raw:1600,stress:'Stress',activity:'Falling'})).status(),200)
    await p.locator('#fall:not([hidden])').waitFor()
    const cards = await p.locator('.metric').allTextContents()
    assert.match(cards[1],/80 bpm/)
    assert.match(cards[1],/Raw 2200 · Mean 2100/)
    assert.match(cards[2],/Stress.*Raw 1600 · Mean 1500/s)
    await p.reload()
    await p.locator('#fall:not([hidden])').waitFor()
    const ready = p.waitForEvent('download')
    await p.click('#csvLog')
    const file = await ready
    const csv = await fs.readFile(await file.path(),'utf8')
    assert.match(csv,/date_ist,time_ist,source,timestamp/)
    assert.match(csv,/SOS acknowledged/)
    assert.match(csv,/Red zone,100/)
    assert.match(csv,/Falling,Stress,80.0,2100.0,1500.0,2,Possible fall/)
    assert.doesNotMatch(csv,/latitude|longitude|pairCode/)
    await p.getByText(/Waiting for device/).waitFor({timeout:13000})
    assert.equal(await p.locator('#fall').isVisible(),false)
    assert.equal(await p.locator('.trace').count(),0)
    assert.deepEqual(errors,[])
    console.log('PASS overview, SOS, raw graphs, device samples, averages, stale data, reload, CSV and origin checks')
  } finally { await browser.close() }
}
run().catch(e=>{console.error(e);process.exitCode=1})
