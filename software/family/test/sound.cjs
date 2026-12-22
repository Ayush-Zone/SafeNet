const {chromium}=require('playwright')
const assert=require('node:assert/strict')
async function run(){
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const page=await browser.newPage()
    page.setDefaultTimeout(5000)
    await page.route('https://tile.openstreetmap.org/**',r=>r.abort())
    await page.addInitScript(()=>{
      window.plays=0
      const AudioElement=window.Audio
      window.Audio=class extends AudioElement {
        constructor(src){
          super(src)
          window.tone=this
          this.addEventListener('playing',()=>window.plays++)
        }
      }
    })
    await page.goto('http://127.0.0.1:8765/#location')
    const waitForPlay=n=>page.waitForFunction(n=>window.plays===n,n)
    await page.click('#soundPreview')
    await waitForPlay(1)
    console.log('Decoded MP3 seconds',await page.evaluate(()=>tone.duration))
    await page.click('#soundPreview')
    assert.ok(await page.evaluate(()=>tone.paused))
    const sample=m=>page.click('[data-metres="'+m+'"]')
    await sample(100)
    await waitForPlay(2)
    await sample(100)
    await sample(200)
    assert.ok(await page.evaluate(()=>tone.paused&&plays===2))
    await page.click('#previewSos')
    await page.click('[data-map=confirmSos]')
    await waitForPlay(3)
    await page.click('[data-map=ackSos]')
    assert.ok(await page.evaluate(()=>tone.paused))
    await page.click('#soundToggle')
    await sample(100)
    assert.ok(await page.evaluate(()=>tone.paused&&plays===3))
    await page.reload()
    assert.equal(await page.textContent('#soundToggle'),'Enable sound')
    console.log('PASS preview, red entry, repeat suppression, SOS, acknowledgement, persistent mute')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
