// Simulate the private HTTPS origin in an isolated Chrome profile with local files.
// No request to the hosted dashboard or the map provider leaves this test.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const path=require('node:path')
const site='https://safenet-family-ranchi.stillvenus514.chatgpt.site'
async function run(){
 const browser=await chromium.launch({channel:'chrome',headless:true})
 try{
  const p=await browser.newPage({serviceWorkers:'block'})
  p.setDefaultTimeout(7000)
  await p.route(site+'/**',r=>{
   const file=new URL(r.request().url()).pathname
   return r.fulfill({path:path.join(__dirname,'../dist',file==='/'?'index.html':file)})
  })
  await p.route('https://tile.openstreetmap.org/**',r=>r.abort())
  const blocked='http://127.0.0.1:8765/link/**'
  await p.route(blocked,r=>r.abort())
  await p.goto(site+'/#location')
  await p.click('[data-map=paired]')
  await p.waitForSelector('#modal[open] a')
  assert.equal(await p.locator('#modal a').getAttribute('href'),'http://127.0.0.1:8765/#location')
  console.log('PASS local dashboard fallback on blocked connection')
  await p.unroute(blocked)
  const cdp=await p.context().newCDPSession(p)
  const {targetInfo}=await cdp.send('Target.getTargetInfo')
  const grant=name=>cdp.send('Browser.setPermission',{permission:{name},setting:'granted',origin:site,browserContextId:targetInfo.browserContextId})
  await grant('local-network-access')
  await grant('loopback-network').catch(()=>{})
  p.on('console',msg=>{if(msg.text().includes('Access to fetch'))console.log(msg.text().slice(0,300))})
  await p.click('#modal [data-map=paired]')
  await p.waitForSelector('#pairCode')
  await p.click('[data-map=stop]')
  console.log('PASS simulated private HTTPS origin to local receiver with network permission')
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
