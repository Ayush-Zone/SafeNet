'use strict'
// Real positions are confined to the active map and never enter family storage.
const locator=(()=>{
 const sourceNames={firebase:'Firebase GPS',simulation:'Simulated point',demo:campus.name,phone:'This device',manual:'Entered coordinates',usb:'USB device',paired:'Android test phone'}
 const receiver='http://127.0.0.1:8765'
 let pair=null,pollTimer=null
 let source='demo',fix=null,message='',generation=0
 let watch=null,reader=null,interval=null,map,tiles,pin,boundary,uncertainty,resize,follow=true
 let sample=null,showZones=false,rings=null
 const position=()=>sample?drill.point(sample):source==='demo'?kid().point:fix?.pos
 const label=()=>sample?'Simulated point':source==='demo'?kid().name+' · Demo':sourceNames[source]
 function release(){
   generation++
   clearTimeout(pollTimer)
   drill.clear()
   sample=null;showZones=false
   if(pair)link('stop',pair.owner).catch(()=>{})
   pair=null
   if(watch!==null)navigator.geolocation.clearWatch(watch)
   watch=null
   if(reader)reader.cancel().catch(()=>{})
   reader=null
   clearInterval(interval)
   fix=null;message='';source='demo';follow=true
 }
 function remove(){
   resize?.disconnect()
   map?.remove()
   map=tiles=pin=boundary=uncertainty=resize=rings=null
 }
 function panel(big){
   if (!big && monitor.isCloud()) source='firebase'
   const demo=source==='demo'
   return `<section class="card mapCard">
    <div class="row head"><h2>${big?campus.name:'Current location'}</h2>
    ${!demo?'<span id="quality" class="badge" aria-live="polite"></span>':big?zoneBadge():
      `<button class="link" data-do="location">${icon('expand',16)} Open map</button>`}</div>
    <div class="map ${big?'big':''}">
      <div id="osm" aria-label="BIT Mesra campus map"></div>
      <span id="tileMessage" role="status" hidden></span>
      <div class="zoom"><button data-map="in" aria-label="Zoom in">${icon('plus',19)}</button><button data-map="out" aria-label="Zoom out">${icon('minus',19)}</button></div>
      <button class="center" data-map="center" aria-label="Fit BIT Mesra campus">${icon('locate-fixed',19)}</button>
    </div>
    <div class="foot">${tile(demo?'school':'map-pin','blue')}<div><b id="fixName">${label()}</b><p id="coords"></p></div>
    ${demo||source==='firebase'?'':'<button class="link" data-map="stop">Stop & clear</button>'}</div>
   </section>`
 }
 function summary(){
   return `<div class="quickTest">
      ${source==='paired'?'<div id="pairInfo"></div>':''}
      ${source==='demo'?'':'<p id="signal" role="status"></p>'}
      ${drill.card()}
    </div>`
 }
 function settings(){
   const demo=source==='demo'
   return `<section class="card settings sourcePanel"><h2>Location source</h2>
     <div class="sourceButtons"><button class="primary" data-map="phone">${icon('locate-fixed',18)} Use my GPS</button>
     <button class="secondary" data-map="manual">${icon('map-pin',18)} Coordinates</button></div>
     <div class="phoneSources"><button class="link serial" data-map="paired">${icon('smartphone',18)} ${source==='paired'?'New pairing code':'Pair Android'}</button>
     <button class="link serial" data-map="usb">${icon('radio',18)} Connect USB device</button></div>
     <div class="divider"></div>
     ${drill.card()}
     ${source==='paired'?'<div id="pairInfo"></div>':''}
     <h3>Campus test area</h3><p>BIT Mesra main campus · Ranchi<br>Approximate <a href="https://www.openstreetmap.org/way/425598192" target="_blank" rel="noopener">OpenStreetMap boundary</a></p>
     ${demo?'':`<p id="signal" role="status"></p>
     <p class="privacy">Leaving Location ends the test. Map tiles reveal the viewed area to OpenStreetMap.</p>`}
   </section>`
 }
 function mount(){
   const el=$('#osm')
   if(drill.current())drill.showSos(drill.current(),source==='paired')
   if(!el)return
   if(!window.L){$('#tileMessage').hidden=false;$('#tileMessage').textContent='Map library unavailable';status();return}
   map=L.map(el,{zoomControl:false,zoomAnimation:false,scrollWheelZoom:false,attributionControl:false,maxZoom:19,minZoom:2,worldCopyJump:true})
   L.control.attribution({prefix:false}).addTo(map)
   boundary=L.polygon(campus.outline,{color:'#235ee7',weight:2,dashArray:'7 5',fillOpacity:.15,interactive:false}).addTo(map)
   fitCampus()
   tiles=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
     maxZoom:19,referrerPolicy:'strict-origin-when-cross-origin',
     attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>'
   })
   let errors=false
   tiles.on('loading',()=>{errors=false})
   tiles.on('tileerror',()=>{errors=true})
   tiles.on('load',()=>{
     if(!el.isConnected)return
     $('#tileMessage').hidden=!errors
     $('#tileMessage').textContent='Some map tiles unavailable'
   })
   tiles.addTo(map)
   map.on('dragstart',()=>{follow=false})
   resize=new ResizeObserver(()=>{
     if(!el.isConnected||!map)return
     map.invalidateSize({pan:false})
     if(follow&&boundary)fitActiveArea()
   })
   resize.observe(el)
   draw()
 }
 function fitActiveArea(){
   if(sample)map?.fitBounds(L.latLng(drill.centre).toBounds(1050),{animate:false,padding:[12,12]})
   else fitCampus()
 }
 function fitCampus(){
   map?.fitBounds(boundary.getBounds(),{paddingTopLeft:[22,22],paddingBottomRight:[48,40],maxZoom:16,animate:false})
 }
 function draw(){
   const plotted=status()
   if(!map)return
   if(showZones&&!rings){
     rings=drill.rings(map)
     if(sample)fitActiveArea()
   }else if(!showZones&&rings){rings.remove();rings=null}
   const pos=position(), demo=source==='demo'
   if(!plotted){
     pin?.remove()
     uncertainty?.remove()
     pin=uncertainty=null
     return
   }
   if(!pin){
     const html=demo?`<span class="osm-avatar">${face()}</span>`:'<span class="osm-dot"></span>'
     pin=L.marker(pos,{title:label(),icon:L.divIcon({className:'gpsMarker',html,iconSize:[44,44],iconAnchor:[22,22]})}).addTo(map)
     pin.bindTooltip(label(),{direction:'bottom',offset:[0,21]})
   }
   pin.setLatLng(pos)
   if(sample){
     const marker=pin.getElement()?.querySelector('.osm-dot')
     if(marker)marker.className='osm-dot '+(sample<=100?'redPoint':sample<200?'amberPoint':'')
   }
   if(fix?.accuracy){
     if(!uncertainty)uncertainty=L.circle(pos,{color:'#058576',weight:1,fillOpacity:.13,interactive:false}).addTo(map)
     uncertainty.setLatLng(pos).setRadius(fix.accuracy)
   }else if(uncertainty){uncertainty.remove();uncertainty=null}
   if(!demo&&follow&&!map.getBounds().contains(pos))fitCampus()
 }
 function status(){
   if(!$('#coords'))return
   const pos=position()
   const manual=source==='manual'||!!sample
   const result=pos?campus.evaluate(pos,source==='demo'||manual?0:fix.accuracy):null
   const coordinates=sample?`${sample} m from the dummy point`:result?.plot?pos.map(n=>n.toFixed(6)).join(', '):
     pos?'Point outside the mapped campus':'Waiting for coordinates'
   if($('#coords').textContent!==coordinates)$('#coords').textContent=coordinates
   const interrupted=source==='phone'&&!!fix&&!!message
   const issue=manual?null:gps.freshness(fix)||(interrupted?'GPS interrupted':null)
   let metres=null, level=null
   if(sample){
     metres=sample
     level=drill.band(sample,0)
   }else if(showZones){
     if(issue||result?.status!=='Inside campus')level=issue||result?.status||'Unavailable'
     else{
       metres=gps.distance(pos,drill.centre)
       level=drill.band(metres,manual?0:fix.accuracy)
     }
   }
   drill.update({preview:source==='demo'||source==='simulation', paired:source==='paired',
     practice:pair?.mode==='practice',connected:!!pair?.mode,showZones,metres,level,sample})
   if(source==='demo')return result?.plot
   if(source==='firebase'){
     $('#quality').textContent=issue||result?.status||'Waiting'
     return result?.plot
   }
   if(source==='paired'){
     const info=$('#pairInfo')
     if((fix||pair?.mode)&&info.childElementCount)info.replaceChildren()
     if(!fix&&pair&&!pair.mode&&!info.childElementCount)showCode(info)
   }
   const quality=sample?'Simulated · Inside campus':pair?.mode==='practice'?'No GPS · Test':issue||result?.status||'No fix'
   const stale=quality==='Stale fix'||interrupted
   const details=fix&&!manual?`${stale?'Last known':'Updated'} ${time(fix.at)} · ${fix.accuracy?'±'+Math.ceil(fix.accuracy)+' m':'Accuracy unknown'}`:''
   const signal=[message,details].filter(Boolean).join(' · ')
   if($('#signal').textContent!==signal)$('#signal').textContent=signal
   if($('#quality').textContent!==quality)$('#quality').textContent=quality
   $('#quality').className='badge '+(quality==='Inside campus'?'good':['Outside campus','Stale fix'].includes(quality)?'alarm':'neutral')
   $('#fixName').textContent=stale&&result?.plot?'Last known point':label()
   $('#osm').classList.toggle('stale',stale)
   return result?.plot
 }
 function start(mode){
   release()
   source=mode
   dialog.close()
   message=mode==='paired'?'Connecting to the laptop…':mode==='phone'?'Waiting for GPS permission…':mode==='usb'?'Waiting for device data…':'Manually entered point · No live updates'
   render()
   interval=setInterval(status,2000)
   return generation
 }
 function accept(p,id){
   if(id!==generation)return
   const next=gps.packet(p)
   if(fix&&next.at<=fix.at)return
   fix=next;message=source==='paired'?'Live phone location':''
   draw()
 }
 async function link(action,owner,timestamp){
   const res=await fetch(receiver+'/link/'+action,{
     method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({owner,timestamp,drills:action==='begin'?true:undefined}),
     credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',
     keepalive:action==='stop',signal:AbortSignal.timeout(4500)
   })
   if(!res.ok)throw Error(res.status===403?'expired':'unavailable')
   return res.json()
 }
 function showCode(info){
   info.innerHTML=`<section class="pairBox"><label for="pairIP">Laptop IP address</label>
     <select id="pairIP"></select><span>Pairing code · 5 min</span>
     <strong id="pairCode"></strong></section>
     <p>On the same Wi-Fi, open <b>SafeNet GPS</b> on Android. Enter these details. Use <b>Pair without GPS</b> for drills or <b>Start sharing GPS</b> on campus. Keep both screens open.</p>
     <details><summary>Get the Android APK</summary><p>Scan on your phone or open this address on trusted private Wi-Fi. You can also transfer the APK by USB.</p>
     <img id="apkQR" alt="Download SafeNet GPS on your phone" hidden>
     <code id="apkAddress"></code></details>`
   const field=$('#pairIP')
   const hosts=pair.hosts.filter(ip=>/^(?:\d{1,3}\.){3}\d{1,3}$/.test(ip))
   for(const ip of hosts)field.add(new Option(ip,ip))
   if(!hosts.length)field.add(new Option('Connect laptop to Wi-Fi',''))
   field.disabled=hosts.length<2
   field.onchange=()=>{
     const png=pair.qr?.[field.value]
     const img=$('#apkQR')
     img.hidden=!png
     if(png)img.src='data:image/png;base64,'+png
     $('#apkAddress').textContent=field.value?'http://'+field.value+':8765/apk':'Reconnect to Wi-Fi and pair again.'
   }
   field.onchange()
   $('#pairCode').textContent=pair.code.match(/.{4}/g).join(' ')
 }
 function endPair(reason){
   if($('#testZone'))dialog.close()
   release();render();notice(reason)
 }
 async function paired(){
   const id=start('paired')
   try{
     const data=await link('begin')
     if(id!==generation){link('stop',data.owner).catch(()=>{});return}
     if(!Array.isArray(data.hosts)||!data.owner||!/^[A-Z2-9]{16}$/.test(data.code))throw Error()
     pair=data
     message='Waiting for your phone'
     status()
   }catch{
     if(id!==generation)return
     release();render()
     modal('Start the GPS receiver',`<p>On your Windows laptop, double-click <b>Start SafeNet GPS.cmd</b> in the family folder. Keep its window open and use the same Wi-Fi on both devices.</p>
       <p>Allow local network access if prompted. If this browser blocks the connection, use the local dashboard on that laptop.</p>
       <a class="primary" href="${receiver}/#location" target="_blank" rel="noopener noreferrer">Open local dashboard</a>
       <button class="link cancel" data-map="paired">Try again</button>`)
     return
   }
   async function poll(){
     if(id!==generation)return
     try{
       const data=await link('read',pair.owner)
       if(id!==generation)return
       if(data.mode && data.mode!==pair.mode){
         pair.mode=data.mode
         message=data.mode==='practice'?'Connected · Choose a distance on the phone':'Connected · Waiting for GPS'
         status()
       }
       if(data.fix)accept(data.fix,id)
       if(data.mode==='practice' && data.sample && data.sample.timestamp> (pair.lastSample||0)){
         pair.lastSample=data.sample.timestamp
         simulate(data.sample.metres)
       }
       if(data.sos)drill.showSos(data.sos,true)
       if(data.logFailed && !pair.warned){
         pair.warned=true
         notice('Phone event storage failed. Keep this screen open and check disk space.')
       }
       pollTimer=setTimeout(poll,1500)
     }catch(err){
       if(id===generation)endPair(err.message==='expired'?'Phone stopped or pairing expired. Location cleared.':'Receiver disconnected. Location cleared.')
     }
   }
   poll()
 }
 function simulate(metres){
   if(!drill.presets.includes(metres))return
   if(source==='demo')source='simulation'
   if(source!=='simulation'&&pair?.mode!=='practice')return
   if (!pair) monitor.log(drill.band(metres,0), 'browser-test', Date.now(), metres)
   sample=metres
   showZones=true
   message=pair?'Android simulation · No GPS':'Browser simulation · No GPS'
   if(!$('#quality'))render()
   else draw()
 }
 async function acknowledge(button){
   const event=drill.current()
   if(!event||event.acknowledged)return
   if(!pair){drill.showSos({...event,acknowledged:true},false);return}
   const id=generation
   button.disabled=true
   try{
     const data=await link('ack',pair.owner,event.timestamp)
     if(id===generation && drill.current()?.timestamp===event.timestamp)drill.showSos(data.sos,true)
   }catch{
     if(id===generation){button.disabled=false;notice('Could not acknowledge. Check the connection and try again.')}
   }
 }
 function phone(){
   const id=start('phone')
   const error=msg=>{
     if(id!==generation)return
     if(watch!==null)navigator.geolocation.clearWatch(watch)
     watch=null;generation++;fix=null;message=msg;render()
   }
   if(!window.isSecureContext||!navigator.geolocation)return error('GPS unavailable. Use HTTPS in a supported browser.')
   try{
     watch=navigator.geolocation.watchPosition(p=>{
       if(id!==generation)return
       try{accept({latitude:p.coords.latitude,longitude:p.coords.longitude,accuracy_m:p.coords.accuracy,timestamp:p.timestamp},id)}
       catch{error('Invalid location. Check GPS and device time, then retry.')}
     },e=>{
       if(id!==generation)return
       if(e.code===1){error('Location blocked. Allow location in your browser settings and try again.');return}
       message=e.code===3?'GPS timed out. Waiting for a new fix.':'Location unavailable. Waiting for a new fix.'
       status()
     },
     {enableHighAccuracy:true,timeout:20000,maximumAge:0})
   }catch{error('Location is blocked in this browser. Try another browser or enter coordinates.')}
 }
 async function serial(){
   const id=start('usb')
   let port,stream
   try{
     port=await navigator.serial.requestPort()
     if(generation!==id)return
     await port.open({baudRate:115200})
     if(generation!==id)return
     stream=port.readable.getReader()
     reader=stream
     const decoder=new TextDecoder()
     let partial=''
     while(generation===id){
       const {value,done}=await stream.read()
       if(done||generation!==id)break
       partial+=decoder.decode(value,{stream:true})
       const lines=partial.split('\n')
       partial=lines.pop()
       if(partial.length>2048)partial=''
       for(const line of lines){
         if(!line.trim())continue
         try{accept(JSON.parse(line),id)}
         catch{message='Invalid GPS message ignored.';status()}
       }
     }
   }catch(e){
     if(id===generation)message=e.name==='NotFoundError'?'No port selected.':'USB connection unavailable. Check the port and retry.'
   }finally{
     if(stream){if(stream===reader)reader=null;stream.releaseLock()}
     if(port?.readable||port?.writable)await port.close().catch(()=>{})
     if(generation===id){fix=null;if(stream)message='USB disconnected.';render()}
   }
 }
 function manual(){
   modal('Enter coordinates',`<p>Paste decimal latitude and longitude from your GPS or device. OpenStreetMap receives requests for the viewed area.</p>
    <form id="manual"><label for="latlon">Latitude, longitude</label><input id="latlon" required placeholder="23.41778, 85.44199" autocomplete="off" maxlength="80">
    <p role="alert" id="invalid"></p><button class="primary">Show on map</button></form>`)
   $('#manual').onsubmit=e=>{
     e.preventDefault()
     let pos
     try{
       const pair=$('#latlon').value.trim().split(/\s*,\s*|\s+/)
       if(pair.length!==2||!pair.every(v=>/^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(v)))throw new Error('Use two decimal numbers, latitude first.')
       pos=gps.point(...pair.map(Number))
     }catch(err){$('#invalid').textContent=err.message;return}
     start('manual');fix={pos};draw()
   }
 }
 document.addEventListener('click',e=>{
   const action=e.target.closest('[data-map]')?.dataset.map
   switch(action){
     case 'in':map?.zoomIn();break
     case 'out':map?.zoomOut();break
     case 'center':
       follow=true
       fitCampus()
       break
     case 'sample':simulate(Number(e.target.closest('[data-metres]').dataset.metres));break
     case 'alerts':drill.toggleAlerts();break
     case 'rings':showZones=!showZones;draw();break
     case 'sos':
       modal('Preview a test SOS?',`<p>This drill is recorded in the local test log when connected. No emergency services or contacts are called.</p>
         <button class="primary danger" data-map="confirmSos">Show test SOS</button><button class="link cancel" data-do="close">Cancel</button>`)
       break
     case 'confirmSos':
       dialog.close()
       if(source==='demo'||source==='simulation')drill.showSos({timestamp:Date.now(),acknowledged:false},false)
       break
     case 'ackSos':acknowledge(e.target.closest('[data-map]'));break
     case 'stop':release();render();break
     case 'paired':paired();break
     case 'manual':manual();break
     case 'phone':case 'usb':{
       const mobile=action==='phone'
       const enabled=mobile||!!navigator.serial
       modal(mobile?'Use this device’s location?':'Connect a GPS device',`<p>${mobile?'Shows the position of the phone or computer viewing this screen. It does not locate a remote child. Allow location only on a device you control.':enabled?'Select an authorized serial port sending GPS JSON lines at 115200 baud. The app reads coordinates only.':'Web Serial is unavailable. Use desktop Chrome or Edge with USB, or paste coordinates.'}</p>
       <p>OpenStreetMap receives tile requests for the viewed area. SafeNet keeps coordinates in this tab only. Stop or leave Location to clear them.</p>
       <button class="primary" data-map="${mobile?'allow':enabled?'connect':'manual'}">${mobile?'Continue to GPS':enabled?'Choose port':'Enter coordinates'}</button>`)
       break
     }
     case 'allow':phone();break
     case 'connect':serial();break
   }
 })
 window.addEventListener('pagehide',()=>{release();remove()})
 window.addEventListener('pageshow',e=>{if(e.persisted)render()})
 function cloudPoint(point){
   if(source!=='firebase')return
   fix=point
   draw()
 }
 return {cloudPoint,panel,settings,mount,remove,release,summary,isDemo:()=>source==='demo'}
})()
