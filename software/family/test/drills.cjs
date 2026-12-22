// Exercise the actual Java packet and the laptop UI without using a person's location.
const { chromium } = require('playwright')
const { spawn } = require('node:child_process')
const { createInterface } = require('node:readline')
const assert = require('node:assert/strict')
const base = 'http://127.0.0.1:8765'

async function run() {
  const browser = await chromium.launch({ channel:'chrome', headless:true })
  let phone
  try {
    const page = await browser.newPage({ viewport:{ width:360, height:800 } })
    const errors = []
    page.on('pageerror', e => errors.push(e.stack))
    page.setDefaultTimeout(6500)
    await page.route('https://tile.openstreetmap.org/**', r => r.abort())
    await page.addInitScript(() => {
      window.notes = []
      window.Notification = class {
        static permission = 'denied'
        static requestPermission() { return Promise.resolve(this.permission) }
        constructor(title, options) { window.notes.push({title, body:options.body}) }
        close() {}
      }
    })
    await page.goto(base+'/#location')
    const click = name => page.locator(`[data-map="${name}"]`).click()
    const sample = metres => page.locator(`[data-metres="${metres}"]`).click()
    const see = text => page.getByText(text, {exact:true}).first().waitFor()
    const noteCount = () => page.evaluate(() => window.notes.length)
    await click('alerts')
    await sample(100)
    await see('100 m · Red zone · Simulated')
    assert.equal(await noteCount(), 0)
    assert.equal(await page.locator('.testRing').count(), 3)
    await click('sos')
    await page.getByRole('button',{name:'Cancel'}).click()
    assert.equal(await page.locator('#drillAlert').isVisible(), false)
    await click('sos'); await click('confirmSos')
    await sample(200); await see('Test SOS preview')
    await click('ackSos'); await see('Test SOS acknowledged')
    await click('stop')
    await page.evaluate(() => { Notification.permission = 'granted' })
    await click('alerts')
    await sample(500); await sample(200); await sample(150); await sample(100); await sample(100)
    assert.equal(await noteCount(), 3)
    for (const width of [320, 390, 780, 1024, 1300]) {
      await page.setViewportSize({width, height:900})
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width)
    }
    await click('paired')
    const code = (await page.locator('#pairCode').innerText()).replaceAll(' ','')
    phone = spawn(process.env.JAVA_HOME+'/bin/java.exe',
        ['-cp','data/local/android-test','in.bitmesra.safenet.Send','drill'],{stdio:['pipe','pipe','inherit']})
    const lines = createInterface({input:phone.stdout})[Symbol.asyncIterator]()
    async function send(command, expected) {
      phone.stdin.write(command+'\n')
      assert.equal((await lines.next()).value, expected)
    }
    await send(code, 'practice'); await see('No GPS · Test')
    await send(100, '0'); await see('100 m · Red zone · Simulated')
    await send('sos', '1'); await see('Test SOS from Android')
    await send(500, '0'); await see('500 m · Normal · Simulated')
    await send('check', '1'); await see('Test SOS from Android')
    const notes = await page.evaluate(() => window.notes)
    assert.equal(notes.filter(n=>n.title.includes('SOS from Android')).length,1)
    assert.ok(notes.every(n => !n.body.includes('85.4385')))
    if (process.env.SAFENET_SHOTS) await page.screenshot({path:process.env.SAFENET_SHOTS+'/sos-linked.png',fullPage:true})
    await page.route('**/link/ack', r=>r.abort(), {times:1})
    await click('ackSos'); await see('Could not acknowledge. Check the connection and try again.')
    await send('check', '1')
    await click('ackSos'); await see('Test SOS acknowledged'); await send('check', '2')
    await send('sos','1'); await see('Test SOS from Android'); await click('ackSos'); await see('Test SOS acknowledged')
    await send('check','2'); await send('stop','stopped'); await see('Inside campus · Demo')
    assert.equal(await page.locator('#drillAlert').isVisible(), false)
    assert.equal(await page.locator('.testRing').count(),0)
    assert.equal(await page.evaluate(c=>JSON.stringify(localStorage).includes(c)||JSON.stringify(localStorage).includes('SOS'), code),false)
    assert.deepEqual(errors, [])
    console.log('PASS isolated preview, denied and granted notification stubs, 5 widths, Java to Python to Chrome, SOS priority, failed acknowledgement, retry, reply to Java, second drill and cleanup')
  } finally {
    phone?.kill()
    await browser.close()
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
