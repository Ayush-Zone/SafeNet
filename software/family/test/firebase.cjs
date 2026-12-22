const {chromium}=require('playwright')
const assert=require('node:assert/strict')
async function run(){
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const p=await browser.newPage({serviceWorkers:'block'})
    const errors=[]
    p.on('pageerror',e=>errors.push(e.message))
    await p.addInitScript(()=>sessionStorage.setItem('safenet-device','firebase'))
    await p.route('https://tile.openstreetmap.org/**',r=>r.abort())
    await p.route('https://www.gstatic.com/firebasejs/**',r=>r.fulfill({
      contentType:'text/javascript',headers:{'Access-Control-Allow-Origin':'*'},
      body:`
        export const initializeApp=c=>c,getDatabase=c=>c,getFirestore=c=>c
        export const ref=(c,path)=>path,doc=(c,...parts)=>parts.join('/')
        export function onValue(path,cb){
          window.healthPath=path
          window.sendHealth=row=>cb({val:()=>row})
          return ()=>window.stopped=true
        }
        export function onSnapshot(path,opt,cb,error){
          window.gpsPath=path
          window.sendGPS=latest=>cb({metadata:{fromCache:false},data:()=>({latest})})
          window.deny=()=>error({code:'permission-denied'})
          return ()=>window.gpsStopped=true
        }`
    }))
    await p.route('**/firebase-config.json',r=>r.fulfill({json:{apiKey:'fixture',projectId:'test',databaseURL:'https://example.invalid'}}))
    await p.goto('http://127.0.0.1:8765/#overview')
    await p.waitForFunction(()=>window.sendHealth && window.sendGPS)
    assert.deepEqual(await p.evaluate(()=>[healthPath,gpsPath]),['devices/VG_001/current','devices/VG_001'])
    await p.evaluate(()=>sendHealth(null))
    assert.match(await p.locator('#streamStatus').innerText(),/No hardware data/)
    await p.evaluate(()=>{
      window.packet={timestamp_ms:1234,hr:0,spo2:0,temp:28,gsr:0,activity:'Falling',confidence:52,fall_detected:false}
      sendHealth(packet)
      sendGPS({timestamp:{toMillis:()=>Date.now()},lat:23.41778,lng:85.44199,zone:'Test',risk_score:0,buzzer:false})
    })
    assert.equal(await p.locator('#fall').isVisible(),false)
    assert.match(await p.locator('.metric').nth(1).innerText(),/— bpm/)
    assert.match(await p.locator('#cloudFields').innerText(),/Test/)
    assert.equal(await p.locator('.gpsMarker').count(),1)
    await p.evaluate(()=>{
      sendHealth({...packet,timestamp_ms:2234,fall_detected:true,hr:80})
      sendHealth({...packet,timestamp_ms:3234,fall_detected:true,hr:90})
      sendGPS({timestamp:Date.now()-65000,lat:23.41778,lng:85.44199})
    })
    assert.equal(await p.locator('#fall').isVisible(),true)
    assert.match(await p.locator('.metric').nth(1).innerText(),/85 bpm/)
    assert.equal(await p.locator('.gpsMarker').count(),0)
    await p.evaluate(()=>deny())
    assert.match(await p.locator('#cloudStatus').innerText(),/denied/)
    await p.selectOption('#feed','device')
    assert.ok(await p.evaluate(()=>window.stopped&&window.gpsStopped))
    assert.deepEqual(errors,[])
    console.log('PASS Firebase SDK fixtures, paths, flags, means, expiry, denial and cleanup')
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
