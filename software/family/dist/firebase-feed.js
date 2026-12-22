'use strict'
const firebaseFeed = (() => {
  const deviceId = 'VG_001'
  const panels = () => `<section class="card firebasePanel">
    <h2>Location &amp; risk</h2><p id="cloudStatus">Connecting to Firestore…</p>
    <dl id="cloudFields"></dl></section>`
  const fields = {
    status:'Status', zone:'Zone', area:'Area', area_category:'Category', risk_score:'Risk score',
    risk_reasons:'Reasons', buzzer:'Buzzer', match_type:'Match', speed_kmh:'Speed (km/h)',
    dwell_sec:'Dwell (s)', weather:'Weather', is_dark:'Dark', nearest_green:'Nearest green',
    nearest_yellow:'Nearest yellow', schedule_mismatch:'Schedule mismatch'
  }
  function showFields(data) {
    const list = $('#cloudFields')
    list.replaceChildren()
    for (const [key,label] of Object.entries(fields)) {
      const value = data?.[key]
      if (value == null || value === '') continue
      const item = document.createElement('div')
      const term = document.createElement('dt')
      const detail = document.createElement('dd')
      term.textContent = label
      detail.textContent = typeof value==='boolean' ? (value?'Yes':'No') :
        typeof value==='object' ? JSON.stringify(value) : String(value)
      item.append(term,detail)
      list.append(item)
    }
  }
  function health(data, timestamp) {
    if (!data || (data.device_id!=null && data.device_id!==deviceId) ||
        !Number.isSafeInteger(data.timestamp_ms) || data.timestamp_ms<0 ||
        !['Falling','Sitting','Sleeping','Standing','Still','Walking'].includes(data.activity) ||
        typeof data.fall_detected!=='boolean') return null
    const read = (n,min,max) => Number.isFinite(n) && n>=min && n<=max ? n : null
    return {timestamp, uptime:data.timestamp_ms, activity:data.activity, fall:data.fall_detected,
      confidence:read(data.confidence,0,100), bpm:read(data.hr,1,300), spo2:read(data.spo2,1,100),
      temp_c:read(data.temp,-50,100), gsr_raw:read(data.gsr,1,4095)}
  }
  function connect(display) {
    const cleanups = []
    let active=true, rows=[], lastUptime=null, advancing=false, fix=null
    const healthStatus = text => { $('#streamStatus').textContent=text }
    const locationStatus = text => { $('#cloudStatus').textContent=text }
    function clearLocation(text) {
      fix=null
      locator.cloudPoint(null)
      showFields(null)
      locationStatus(text)
    }
    function expired(point) {
      const time=new Date(point.at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})
      clearLocation('GPS expired · Last fix '+time+' IST')
    }
    function refresh() {
      const now=Date.now()
      if (fix && gps.freshness(fix,now)) expired(fix)
      if (!rows.length) return
      rows=rows.filter(r=>now-r.timestamp<10000 && r.timestamp<=now)
      display(rows,now)
      const last=rows.at(-1)
      if (!last) {
        advancing=false
        healthStatus('No new hardware data in 10 s')
        return
      }
      const state=now-last.timestamp>3000?'Delayed':advancing?'Receiving':'Last snapshot · Age unknown'
      healthStatus(state+' · Uptime '+Math.floor(last.uptime/1000)+' s')
    }
    function onHealth(snapshot) {
      const data=snapshot.val()
      const row=health(data,Date.now())
      if (!row) {
        rows=[]
        lastUptime=null
        advancing=false
        display([],Date.now())
        healthStatus(data==null?'No hardware data · Waiting for '+deviceId:'Invalid hardware snapshot')
        return
      }
      if (row.uptime===lastUptime) return
      advancing=lastUptime!==null && row.uptime>lastUptime && rows.length>0
      if (!advancing) rows=[]
      lastUptime=row.uptime
      rows.push(row)
      refresh()
    }
    function onLocation(snapshot) {
      const data=snapshot.data()?.latest
      if (snapshot.metadata.fromCache) return clearLocation('Waiting for Firestore server')
      if (!data) return clearLocation('No latest location')
      let stamp=data.timestamp?.toMillis?.() ?? data.timestamp
      if (typeof stamp==='number' && stamp<1e11) stamp*=1000
      let point
      try {
        point=gps.packet({latitude:data.lat,longitude:data.lng,accuracy_m:data.accuracy_m,timestamp:stamp})
      } catch { return clearLocation('Invalid GPS or timestamp') }
      if (gps.freshness(point)) return expired(point)
      if (fix && point.at<fix.at) return
      fix=point
      locator.cloudPoint(point)
      if (!campus.evaluate(point.pos,point.accuracy).plot) {
        showFields(null)
        locationStatus('Outside BIT Mesra campus')
        return
      }
      showFields(data)
      locationStatus('Firestore · '+new Date(point.at).toLocaleTimeString('en-IN',{timeZone:'Asia/Kolkata'})+' IST')
    }
    const sdk='https://www.gstatic.com/firebasejs/11.10.0/firebase-'
    // Copy firebase-config.example.json to firebase-config.json and fill in the Firebase web settings.
    const settings = fetch('./firebase-config.json', {cache:'no-store'}).then(async response=>{
      if (!response.ok) throw new Error('Firebase settings missing')
      const config = await response.json()
      if (!config.apiKey || !config.databaseURL || !config.projectId) throw new Error('Firebase settings missing')
      return config
    })
    const app=Promise.all([settings,import(sdk+'app.js')]).then(([config,api])=>
      api.initializeApp(config,'safenet-monitor'))
    const reason=e=>e.message==='Firebase settings missing'?'Configure firebase-config.json':String(e.code||'').toLowerCase().includes('permission')?'Read access denied':'Connection unavailable'
    Promise.all([app,import(sdk+'database.js')]).then(([instance,api])=>{
      if (!active) return
      const path=api.ref(api.getDatabase(instance),'devices/'+deviceId+'/current')
      cleanups.push(api.onValue(path,s=>{if(active) onHealth(s)},e=>{
        if (!active) return
        rows=[]
        display([],Date.now())
        healthStatus('Hardware · '+reason(e))
      }))
    }).catch(e=>{if(active) healthStatus('Hardware · '+reason(e))})
    Promise.all([app,import(sdk+'firestore.js')]).then(([instance,api])=>{
      if (!active) return
      const path=api.doc(api.getFirestore(instance),'devices',deviceId)
      cleanups.push(api.onSnapshot(path,{includeMetadataChanges:true},
        s=>{if(active) onLocation(s)},e=>{if(active) clearLocation('Firestore · '+reason(e))}))
    }).catch(e=>{if(active) clearLocation('Firestore · '+reason(e))})
    const timer=setInterval(refresh,1000)
    return ()=>{
      active=false
      clearInterval(timer)
      for (const stop of cleanups) stop()
    }
  }
  return {deviceId,connect,panels}
})()
