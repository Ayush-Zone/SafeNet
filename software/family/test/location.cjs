// All coordinates and USB events are synthetic. No requests to a tile server.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
async function run(){
 const browser=await chromium.launch({channel:'chrome',headless:true})
 try{
  const p=await browser.newPage({viewport:{width:390,height:844}})
  const errors=[]
  p.on('pageerror',e=>errors.push(e.stack))
  p.setDefaultTimeout(4500)
  await p.route('https://tile.openstreetmap.org/**',r=>r.abort())
  await p.addInitScript(()=>{
   Object.defineProperty(navigator,'geolocation',{value:{
    watchPosition(ok,bad){window.emit=ok;window.rejectGPS=bad;return 9},
    clearWatch(id){window.cleared=id}
   }})
   Object.defineProperty(navigator,'serial',{value:{requestPort:async()=>({
    async open(){this.readable=new ReadableStream({start(c){window.feed=c}})},
    async close(){window.closedPort=true}
   })}})
  })
  await p.goto('http://127.0.0.1:8765/#location')
  const action=name=>p.locator('[data-map="'+name+'"]').click()
  const see=text=>p.getByText(text,{exact:true}).first().waitFor({state:'visible'})
  const send=(latitude,longitude,age=0,accuracy=8)=>p.evaluate(({latitude,longitude,age,accuracy})=>window.emit({coords:{latitude,longitude,accuracy},timestamp:Date.now()-age}),{latitude,longitude,age,accuracy})
  await see('Some map tiles unavailable')
  assert.equal(await p.locator('.leaflet-control-attribution a').getAttribute('href'),'https://www.openstreetmap.org/copyright')
  assert.equal(await p.evaluate(()=>typeof window.emit),'undefined')
  await action('manual');await p.fill('#latlon','91,2');await p.click('#manual button')
  await p.locator('#invalid:not(:empty)').waitFor()
  await p.fill('#latlon','23.41778, 85.44199');await p.click('#manual button')
  await see('23.417780, 85.441990');await see('Inside campus')
  await action('phone');await action('allow')
  await p.evaluate(()=>window.rejectGPS({code:1}));await p.getByText(/Location blocked/).waitFor()
  await action('phone');await action('allow')
  await send(23.41778,85.44199,65000);await see('Stale fix')
  await send(23.41778,85.44199);await see('Inside campus')
  await action('rings')
  await send(23.419,85.4385);await see('0 m · Red zone · Test zone')
  await p.evaluate(()=>window.rejectGPS({code:3}));await see('GPS interrupted')
  await p.getByText(/GPS timed out/).waitFor()
  await see('23.419000, 85.438500')
  await send(23.4199,85.4385);await see('Inside campus');await see('100 m · Uncertain · Test zone')
  await send(23.421,85.4385);await see('222 m · Normal · Test zone')
  await action('rings')
  await send(23.4116966,85.4354427,0,25);await see('Near campus boundary')
  await send(23.45,85.44);await see('Outside campus')
  await p.locator('#osm .gpsMarker').waitFor({state:'detached'})
  await send(23.41778,85.44199,5000);await see('Point outside the mapped campus')
  assert.equal(await p.evaluate(()=>JSON.stringify(localStorage).includes('85.44199')),false)
  await action('stop');await see('Inside campus · Demo')
  assert.equal(await p.evaluate(()=>window.cleared),9)
  await send(23.41778,85.44199);await see('Inside campus · Demo')
  await action('phone');await action('allow')
  await send(23.41778,85.44199);await p.evaluate(()=>window.rejectGPS({code:1}))
  await p.getByText(/Location blocked/).waitFor();await send(23.419,85.4385)
  await see('Waiting for coordinates');await action('stop')
  await action('usb');await action('connect')
  await p.waitForFunction(()=>window.feed!==undefined)
  await p.evaluate(()=>{
   const text=JSON.stringify({latitude:23.415,longitude:85.437,accuracy_m:6,timestamp:Date.now()})
   for(const bit of ['bad\n',text.slice(0,23),text.slice(23)+'\n'])window.feed.enqueue(new TextEncoder().encode(bit))
  })
  await see('23.415000, 85.437000')
  await p.getByRole('link',{name:'Overview'}).click()
  await p.waitForFunction(()=>window.closedPort)
  await p.getByRole('link',{name:'Location'}).click()
  await see('Inside campus · Demo')
  assert.deepEqual(errors,[])
  console.log('PASS map fallback, attribution, manual entry, GPS denial, timeout recovery, range uncertainty, stale and reordered fixes, campus inside, edge and outside states, clear, fragmented USB data, disconnect and storage isolation')
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
